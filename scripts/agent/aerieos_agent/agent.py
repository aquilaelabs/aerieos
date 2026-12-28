"""The agent: the loop that says hello, takes jobs and runs them, composed from the parts beside it."""
import contextlib
import hashlib
import hmac
import os
import re
import shutil
import signal
import subprocess
import sys
import threading
import time
import traceback
from . import AGENT_VERSION, base, files, legacy
from .coverage import _COV_OUT, _cov_write
from .base import BEAT_S, CHANNEL, REFUSED, RUNNER_DIAG_KEEP, SESSION_WALL, TRIAL_S
from .base import FS_REFUSED, NotHeld, cap_file, fs_holds, log, log_once, own_digest, own_path, prune_dir
from .base import back_note, selfcheck, test_lock_ready, trial_begin, trial_give_way, trial_note, trial_passed
from . import controller
from .controller import CA_PIN, KEY_PIN, Controller, address_ok
from .stores import STATE_LOCK, console_said, load_state, pin_release, pin_spare, save_state, tc_root, use_scope
from .toolchains import listing_owed, share_images, tc_replace
from .sessnet import SessionNet, session_net_kept
from .runners import RunnersMixin, runner_dirs
from .census import Sampler, census, store_part
from .jobs import Job
from .ftp import FtpServers
from .wssync import WorkspaceSync
from .claudesync import ClaudeMirror
from .screen import ScreenRelay
from .sessions import Screens, SessionWatch, SessionsMixin
from .statewatch import StateWatch
from .accounts import AccountsMixin, kept_lookup
from .tokens import TokensMixin
from .workspace import WorkspaceMixin
from .work import WorkMixin
from .scan import ScanMixin
from .configplane import ConfigPlaneMixin
from .osimage import OsImageMixin
from .shares import SharesMixin
from .pools import PoolsMixin
from .array import ArrayMixin
from .adopt import AdoptMixin
from .console import ConsoleMixin, apply as console_apply
from .power import PowerMixin
from .extmounts import ExtMountsMixin
from .backups import BackupsMixin
from .packconfig import PackConfigMixin
from .vms import VmsMixin
from . import http80
from . import storage


# A key's pin, whole: KEY_PIN and the base64 of a sha256.
KEY_PIN_WHOLE = re.compile(re.escape(KEY_PIN) + r"[A-Za-z0-9+/]{43}=")


def follow(state, url="", expect="", pin=""):
    """The knock: `state["move"]` names where and
    what to expect, or `url` and `expect` do (the follow verb, run by hand
    on a node that outlived the old controller, which may name the new
    home's key with `pin`). The new address is asked, with the node's own
    token, for the answer only a holder of the move key gives; right, the
    state takes the controller there (its address and TLS pin) and is
    written. (True, "") or (False, why); an empty why is nothing to knock on.

    A node that holds its controller to a key never knocks without one, and
    never over plain http: its token, and on a refusal the tokens it held
    before, go only to whoever answers a handshake under the key the move
    named (the hello that armed it came down the pinned channel) or, with
    none named, under the key this node holds, which a controller takes to
    its new home with the rest of its state. An address the move names as
    http is asked over TLS on the same port. From the answer such a node
    takes an https address of the one shape and a key's pin, and nothing
    else: no plain http and no other kind of pin is written into it. A node
    reached through a public hostname knocks and stays under the system's
    authorities. A node on plain http, or one from before key pins that
    was named none, knocks as it did."""
    mv = dict(state.get("move") or {})
    if url and expect:
        mv = {"url": str(url), "expect": str(expect), "pin": str(pin or "")}
    to = str(url or mv.get("url") or "").rstrip("/")
    if not to or not mv.get("expect"):
        return False, ""
    held = str(state.get("pin") or "")
    named = mv.get("pin") if isinstance(mv.get("pin"), str) and KEY_PIN_WHOLE.fullmatch(mv["pin"]) else ""
    under = ""
    if held == CA_PIN:
        under = CA_PIN
    elif held.startswith(KEY_PIN):
        under = named or held
    elif named and (to.startswith("https://") or held):
        # The key the move named, for a node that pinned a certificate
        # before keys were pinned or holds no pin yet.
        under = named
    if under:
        if to.startswith("http://") and under != CA_PIN:
            to = "https://" + to.split("://", 1)[1]
        if not address_ok(to, https=True):
            return False, f"the move's new address {to[:120]} is not https://host[:port], and this node knocks only under its pin: it stays"
    try:
        ctl = Controller(to, state["token"], under)
        st, r = ctl.call("moved", {"node": state.get("node_id", "")}, timeout=20)
        # A token handed out after the bundle was packed is one the new
        # home never saw: this node taken back there by one it held
        # before, as a hello does at a restored controller, and asked again.
        if st == 401 and _recover_at(ctl, state):
            st, r = ctl.call("moved", {"node": state.get("node_id", "")}, timeout=20)
    except Exception as e:                                   # noqa: BLE001 (a knock that fails is tried again)
        return False, f"the move's new address {to} did not answer: {e}"
    if st == 401:
        return False, f"the move's new address {to} does not know this node by any token it holds: run the line its Nodes page gives it there"
    if st != 200 or not isinstance(r, dict):
        if not st and under:
            why = str(r.get("error") or "") if isinstance(r, dict) else ""
            return False, f"the move's new address {to} did not answer under the pin this node knocks with ({why[:160]})"
        return False, f"the move's new address {to} answered {st}: not the controller yet"
    # The proof: the challenge the old controller told this node to
    # expect, which only a holder of the move key (the controller once
    # restored there) can say back.
    got = str(r.get("answer") or "")
    if not got or not hmac.compare_digest(got, str(mv.get("expect") or "")):
        return False, f"{to} answered the knock with the wrong answer: not the controller that moved"
    said = str(r.get("url") or "").rstrip("/")
    # The new address, its pin and the move's end written as one change
    # with their save (stores.STATE_LOCK): no other save lands half of it.
    with STATE_LOCK:
        if under:
            # Knocked under a pin: only an https address of the one shape is
            # taken from the answer, and only a key's pin; with neither, the
            # address knocked at and the pin knocked under are kept.
            state["controller"] = said if said and address_ok(said, https=True) else to
            if under == CA_PIN:
                state["pin"] = CA_PIN
            else:
                answered = r.get("pin") if isinstance(r.get("pin"), str) and KEY_PIN_WHOLE.fullmatch(r["pin"]) else ""
                state["pin"] = answered or under
        else:
            state["controller"] = said if said and address_ok(said) else to
            if r.get("pin"):
                state["pin"] = str(r.get("pin"))
            elif not r.get("url"):
                # The address knocked at is kept, so its certificate is the
                # one just met there, which answered the challenge; plain http has
                # none.
                seen = getattr(ctl, "seen_pin", "") or ""
                if seen:
                    state["pin"] = seen
                else:
                    state.pop("pin", None)
        state.pop("move", None)
        save_state(state)
    return True, ""


def _recover_at(ctl, state):
    """This node taken back at `ctl` by a token it held before (its
    current one first, then the month's past ones, newest first), the
    fresh token answered written into `state` as a rotation's is. True
    when it was."""
    nid = state.get("node_id") or ""
    held = [state.get("token") or ""] + [p[0] for p in (state.get("past_tokens") or [])
                                         if isinstance(p, list) and p and isinstance(p[0], str)]
    held = [t for i, t in enumerate(held) if t and t not in held[:i]]
    if not nid or not held:
        return False
    for i in range(0, len(held), RECOVER_CHUNK):
        st, r = ctl.call("recover", {"node": nid, "tokens": held[i:i + RECOVER_CHUNK]}, timeout=30)
        if st == 200 and isinstance(r.get("token"), str) and r["token"].startswith("bbn_"):
            now = int(time.time())
            with STATE_LOCK:
                old = state.get("token") or ""
                past = [p for p in (state.get("past_tokens") or []) if isinstance(p, list) and len(p) == 2 and p[0] != old]
                state["past_tokens"] = ([[old, now]] if old else []) + past[:PAST_MOST - 1]
                state["token"] = r["token"]
                save_state(state)
            ctl.token = r["token"]
            log("the move's new address knew this node by a token from before its newest: taken back there")
            return True
        if st != 401:
            return False
    return False



# A node's past tokens kept for a restored controller:
# a month of them, at most PAST_MOST, offered RECOVER_CHUNK a call.
PAST_KEEP_S = 30 * 86400
PAST_MOST = 9000
RECOVER_CHUNK = 200

# What a call says when nobody is listening at the controller's port yet: a
# restart under way.
RESTARTING = re.compile(r"ConnectionRefused|RemoteDisconnected|ConnectionReset|Connection refused")


def turn_part(turn, name, fn, *a):
    """One part of the agent's turn, run and timed into `turn`. One
    that raises is that part's alone: logged once an hour with where,
    and None, as a part with nothing to say, so the other passes and the
    work poll still run."""
    t0 = time.monotonic()
    try:
        return fn(*a)
    except Exception as e:                                   # noqa: BLE001 (logged; the rest of the turn goes on)
        log_once(f"turn-{name}", f"{name}: {type(e).__name__}: {e}\n"
                                 + traceback.format_exc(limit=8).rstrip())
        return None
    finally:
        ms = int((time.monotonic() - t0) * 1000)
        if ms >= 20:
            turn[name] = turn.get(name, 0) + ms


def keep_turning(turns, pause=5):
    """turns taken up again whenever it raises, after `pause` seconds, and
    the fault logged: one exception in the loop's own code ended the
    agent with no bye, its running jobs orphaned and read lost, and a fault
    that came back restarted it every five seconds with a census each start.
    SystemExit and KeyboardInterrupt still end it, as a stop should."""
    while True:
        try:
            turns()
        except Exception as e:                               # noqa: BLE001 (logged, the next turn taken)
            log_once("turn", f"a turn failed: {type(e).__name__}: {e}\n"
                             + traceback.format_exc(limit=8).rstrip())
            time.sleep(pause)


class Agent(WorkspaceMixin, SessionsMixin, WorkMixin, ConfigPlaneMixin, RunnersMixin, VmsMixin, OsImageMixin, SharesMixin, PoolsMixin, ArrayMixin, AdoptMixin, ConsoleMixin, PowerMixin, ExtMountsMixin, BackupsMixin, PackConfigMixin, AccountsMixin,
            TokensMixin, ScanMixin):
    def __init__(self, state):
        self.state = state
        # Its own directory under the toolchain store, by its node id,
        # before anything reads where its toolchains are.
        use_scope((state.get("stores") or {}).get("toolchains") or "", state.get("node_id"))
        self.own_toolchains()
        # Where a job's bundle is on this node's store, for the readers of
        # the coding agents' rows on a node whose root keeps none.
        base.store_bundle = lambda: os.path.join(tc_root(self.state), ".bb", "current") if tc_root(self.state) else ""
        self.legacy_sweep()
        # The controller on this very machine met under another key (a
        # restore or a move landed here) is taken and kept (controller.py
        # own_controller_key), where this node refused it from then on.
        controller.on_repin = self.took_own_key
        self.ctl = Controller(state["controller"], state["token"], state.get("pin", ""))
        self.quiet = 0                    # hellos in a row the controller did not answer (a move's knock)
        self.jobs = {}
        self.lock = threading.Lock()
        self.sampler = Sampler()
        self.poll = 25
        self.hello_at = 0
        self.hello_said = False           # a hello has been answered once this process
        self.census_asked = False         # a hello asked for again has its census on the way
        self.census_stale = False         # ...and was asked for once more meanwhile
        self.census_again = False         # ...or once more after it is said (hello_again)
        self.controller_digest = ""
        self.controller_sig = ""          # the release's signature over that digest, where the build has one
        self.controller_keys = []         # the release keys the controller's build names (release.first_pin)
        self.controller_spare = None      # the release key's signed word for its spare (release.spare_pin)
        self.warned_caps = False
        # The session half (roadmap #24): whether its terminals are set up,
        # the bundle they run bb-tty from, and when the last start was tried.
        self.session_up = False
        self.term_kinds = {}
        self.session_bundle = ""          # the digest the terminals run from
        self.session_digest = ""          # the digest bundle() last fetched
        self.bundle_named = ""            # the digest the controller's last hello named for its bundle
        self.bundle_refused = None        # a bundle refused (release.may_keep_bundle): {digest, trust, why, cause}
        self.session_tried = 0
        self.session_stale = ""           # a newer bundle's directory, for the loop to restart onto
        self.session_bound = ""           # the address the relay was bound to, to notice it moving
        # The census for the loop's next hello, taken beside the loop rather
        # than in it: the thread, and what it came back with.
        self.census_thread = None
        self.census_next = None
        self.fw_checked = 0.0             # when the session ports' firewall rule was last checked
        self.tool_lock = threading.Lock()  # the session tool's files, written from two threads
        self.sessnet = SessionNet(self)    # each session kept to its own project's network
        self.screens = Screens(self.screen_text)     # whether each agent's screen goes on changing, beside what its hooks say
        self.sesswatch = SessionWatch(self)  # its sessions reported as they change
        self.statewatch = StateWatch(self)  # ...and what else changes by itself (its VMs)
        self.ftp = FtpServers(self)        # a project's file access over FTP
        # The console's admin account made again from its kept hash: the
        # OS's root forgets it at every boot.
        try:
            console_apply()
        except (OSError, subprocess.SubprocessError) as e:
            log(f"console: the admin account was not made: {e}")
        # http://THE-MACHINE/ finds the dashboard, on its own machine.
        http80.start()
        self.screen = ScreenRelay(self)    # its VMs' screens, for the dock
        self.wssync = WorkspaceSync(self)  # its projects as a synced copy, where it holds them so
        self.claudesync = ClaudeMirror(self, self.wssync)  # ...and its sessions' conversations with them
        # The runner as a child of this process where there is no systemd:
        # run.sh in the foreground, supervised here.
        self.runner_procs = {}            # runner directory -> its process
        self.runner_tried = {}            # runner directory -> when it was last started

    def legacy_sweep(self):
        """The copies of a coding agent an earlier release installed here
        its own way, taken away once the store holds that agent's pack
        (legacy.py). At a start and after a toolchain job; never the
        reason either fails."""
        try:
            home = str(base.SESSION.get("home") or "")
            if not home and self.session_account():
                import pwd
                home = pwd.getpwnam(self.session_account()).pw_dir
            if legacy.sweep(tc_root(self.state), home) and getattr(self, "session_up", False):
                self.session_renew()
        except Exception as e:            # noqa: BLE001  (a leftover copy is not worth the agent)
            log(f"coding agents: the copies an earlier release left here were not looked at ({e})")

    # -- privilege ---------------------------------------------------------
    def own_toolchains(self):
        """The toolchains kept on this node's own disk, mounted at their
        places in the store again where a restart dropped the mounts
        (toolchains.tc_replace). Never the reason a start or a hello fails."""
        try:
            tc_replace(tc_root(self.state), self.drop_privileges({}))
        except Exception as e:            # noqa: BLE001  (a mount is not worth the agent)
            log(f"toolchains: the ones on this node's own disk were not looked at ({e})")

    def drop_privileges(self, env):
        """Popen keywords that make the child the enrolled account. Empty
        when there is nothing to drop (not root, or enrolled as root on
        purpose). Popen's own user/group/extra_groups rather than a
        preexec_fn: this process has job threads, and a fork hook that runs
        between fork and exec can deadlock on a lock another thread held."""
        who = self.as_user(env, self.state.get("user") or "")
        if not who:
            env.setdefault("HOME", self.job_home())
        return who

    def docker_by_root(self):
        """Whether docker work here is the root agent's own: the
        controller's machine, where the job and session accounts stay out of
        the docker group because docker is root over the controller, so
        docker runs from this process, as this machine's VMs do."""
        try:
            return os.geteuid() == 0 and os.path.getsize(SESSION_WALL) > 0
        except OSError:
            return False

    def job_home(self):
        """A home a job run as this agent's own account can write: its own,
        or one under the data store where it has none. Run as a uid with no
        passwd entry, a job had no HOME at all and npm stopped on
        uv_os_homedir (diagnostics #122)."""
        home = os.environ.get("HOME") or os.path.expanduser("~")
        if home and home != "/" and os.path.isdir(home) and os.access(home, os.W_OK):
            return home
        home = os.path.join((self.state.get("stores") or {}).get("data") or "/tmp", "home")
        with contextlib.suppress(OSError):
            os.makedirs(home, mode=0o700, exist_ok=True)
        return home

    def as_user(self, env, user):
        """The same, for a named account: jobs drop to the enrolled one,
        sessions to the session one (roadmap #24), and they are different
        accounts on purpose."""
        if os.geteuid() != 0 or not user or user == "root":
            return {}
        import grp
        import pwd
        try:
            pw = pwd.getpwnam(user)
        except KeyError as e:
            raise RuntimeError(f"enrolled account {user!r} does not exist here") from e
        env.update({"HOME": pw.pw_dir, "USER": user, "LOGNAME": user})
        # Every group read once a minute, not once a job (accounts.kept_lookup).
        groups = kept_lookup(("groups", user), lambda: [g.gr_gid for g in grp.getgrall() if user in g.gr_mem])
        return {"user": pw.pw_uid, "group": pw.pw_gid, "extra_groups": groups}

    # One hello at a time, from its call to the token it answers being
    # taken, and the same around a token gone back to or recovered: a hello
    # is said on job threads beside the loop's, each answer retires the
    # token the one before handed out, and two answered out of order would leave
    # this node presenting a retired one. The class's, so an agent made
    # without its start has it.
    token_lock = threading.Lock()

    def take_token(self, new):
        """The controller's next token for this node: kept in
        node.json in place of the old one and used from the next call. The
        old one is remembered for the screen relay's grace, since the
        controller signs with it until this node has used the new one."""
        if not isinstance(new, str) or not new.startswith("bbn_") or new == self.state.get("token"):
            return
        # Written first and used only once it is: a node.json that kept the
        # old token past a restart would present a retired one, which reads
        # as a stolen copy and revokes this node. Under STATE_LOCK from the
        # copy to the record's own change, so no other save writes the old
        # token over the new between the two.
        # The tokens of the last month kept, newest first: a controller
        # restored from a backup knows one of them.
        now = int(time.time())
        with STATE_LOCK:
            old = self.state.get("token") or ""
            past = [p for p in (self.state.get("past_tokens") or []) if isinstance(p, list) and len(p) == 2
                    and isinstance(p[0], str) and isinstance(p[1], int) and now - p[1] < PAST_KEEP_S]
            # A token already among them (the one token_back went back to)
            # keeps its place: the newer one it stood in for stays ahead of it.
            past = ([[old, now]] if old and old not in [p[0] for p in past] else []) + past
            try:
                save_state(dict(self.state, token=new, past_tokens=past[:PAST_MOST]))
            except OSError as e:
                log(f"the controller's next token was not kept, so the current one stays: {e}")
                return
            self.prev_token = (old, time.monotonic())
            self.state["token"] = new
            self.state["past_tokens"] = past[:PAST_MOST]
        self.ctl.token = new

    def recover_token(self):
        """This node taken back by a controller that does not know its
        newest token: a controller restored from a backup or a copy of its
        settings older than this node's last hello holds one of the tokens
        this node was handed before. The month's tokens offered newest first,
        a few hundred a call; the fresh token the controller answers taken as
        a rotation's is. True when it was."""
        past = [p[0] for p in (self.state.get("past_tokens") or []) if isinstance(p, list) and p and isinstance(p[0], str)]
        if not past or not self.state.get("node_id"):
            return False
        with self.token_lock:
            for i in range(0, len(past), RECOVER_CHUNK):
                st, r = self.ctl.call("recover", {"node": self.state["node_id"], "tokens": past[i:i + RECOVER_CHUNK]}, timeout=30)
                if st == 200 and isinstance(r.get("token"), str):
                    log("the controller knew this node by a token from before its newest (a restored record): taken back")
                    self.take_token(r["token"])
                    return True
                if st != 401:
                    return False
        return False

    def token_back(self):
        """The token before the last rotation tried again when the
        controller says it does not know the newest: a controller
        back from a restart with a record older than its last hello
        (25 minutes of its write-ahead log dropped on a FUSE share) still
        holds the one it handed out before, live there until the newer one
        is used. A token this node was handed is what it presents on every
        call, so a controller that retired it answers as it would have, and
        nothing is weaker. Once per rotation; written first, as take_token
        writes. True when there was one to go back to."""
        with self.token_lock:
            return self._token_back()

    def _token_back(self):
        prev, _ = getattr(self, "prev_token", None) or ("", 0)
        if not prev or prev == self.state.get("token"):
            return False
        # The newest is kept among the past, ahead of the one gone back to:
        # a controller that refused it may not be the one that issued it (a
        # move's new home), and the one that did takes this node back
        # by it once it is here again.
        with STATE_LOCK:
            newest = self.state.get("token") or ""
            past = [p for p in (self.state.get("past_tokens") or []) if isinstance(p, list) and len(p) == 2 and p[0] != newest]
            past = ([[newest, int(time.time())]] if newest else []) + past
            try:
                save_state(dict(self.state, token=prev, past_tokens=past[:PAST_MOST]))
            except OSError as e:
                log(f"the token before was not kept, so the newest stays: {e}")
                return False
            self.state["past_tokens"] = past[:PAST_MOST]
            self.state["token"] = prev
        log("the controller does not know this node's newest token; the one it handed out before is tried")
        self.ctl.token = prev
        self.prev_token = None
        return True

    # -- the channel -------------------------------------------------------
    def census_take(self):
        """The census a hello carries. The layout's one standing rule first,
        kept by the running agent (never by `enroll`, which may run with a
        store it cannot write yet)."""
        try:
            share_images((self.state.get("stores") or {}).get("toolchains") or "")
        except OSError as e:
            log(f"toolchain store: could not share the images ({e})")
        # The relay's certificate, asked for again while there is none, so
        # it is in this census once the machine can make one.
        if getattr(self, "screen", None) is not None:
            self.screen.again()
        said = census(self.state)
        # The roots the file explorer may be asked for are this census's own.
        files.note_roots(said)
        # ...and the toolchain store a pack's skill is read from is this machine's own.
        files.note_store(tc_root(self.state))
        return said

    def hello_step(self):
        """The loop's ten-minute hello, with its census taken on a thread
        beside the loop. The census asks the slow questions (the
        toolchain store, docker, the session half), and the loop used to
        stand still for it right after holding a full-length work poll; the
        controller stamps last heard from at the start of each work call and
        at the end of hello, and reads a node unheard for three polls as not
        answering, so a census slower than fifty seconds put "its agent is
        not answering" on every project row for one poll. Now the loop keeps
        polling while the census is taken, and says hello with it once it
        is there. Returns hello's (status, answer) when one was said, and
        None while the census is still being taken. The first hello of the
        process is said at once, as it always was: nothing here should run
        before the controller has heard from this agent.

        A hello asked for again (the clock zeroed by the controller's nudge,
        a refusal, or a job that changed the machine) is said with a census
        of its own, a census still on its way from before the ask let go,
        and that census is taken beside the loop too: it used to be taken
        on the loop, a minute on a busy node with no work poll meanwhile,
        and a controller nudging once a minute kept the node in census all
        day while every docker ps the Containers page sent waited its 25s out and
        was taken back."""
        if not self.hello_at and not getattr(self, "hello_said", False):
            self.census_thread = None
            self.census_next = None
            return self.hello()
        if not self.hello_at and not getattr(self, "census_asked", False):
            self.census_thread = None
            self.census_next = None
            self.census_asked = True
        if self.census_thread is not None and not self.census_thread.is_alive() \
                and getattr(self, "census_stale", False):
            # Asked for again while this one was on its way: what it found is
            # from before the change the ask was about, so it is let go and a
            # fresh one taken before the hello (the
            # toolchain census a refusal asked for came back without the
            # toolchain that had just been installed).
            self.census_stale = False
            self.census_thread = None
            self.census_next = None
        if self.census_thread is None:
            self.census_next = None

            def take():
                try:
                    self.census_next = self.census_take()
                except Exception as e:                               # noqa: BLE001
                    log(f"census: {type(e).__name__}: {e}")
            self.census_thread = threading.Thread(target=take, daemon=True, name="census")
            self.census_thread.start()
            return None
        if self.census_thread.is_alive():
            return None
        self.census_thread = None
        self.census_asked = False
        c, self.census_next = self.census_next, None
        again, self.census_again = getattr(self, "census_again", False), False
        said = self.hello(taken=c) if c is not None else self.hello()
        if again:
            # Asked for while that one was on its way and nothing here had
            # changed: it is said, and the one the ask is owed starts now.
            self.hello_at = 0
        return said

    def census_beating(self):
        """census_take on the loop, with the controller told every twenty
        seconds that this node is still here: the census asks the slow
        questions, over a minute on a busy node, and with the work poll
        stopped for it the node read as not answering on every project row.
        """
        done = threading.Event()

        def beat():
            while not done.wait(BEAT_S):
                self.ctl.call("beat", {}, timeout=10)
        threading.Thread(target=beat, name="beat", daemon=True).start()
        try:
            return self.census_take()
        finally:
            done.set()

    def hello(self, taken=None):
        # `running` is the list of job ids this process still holds. The
        # controller reconciles against it: a job its row says is running
        # here that this agent does not know was lost with a restart, and is
        # failed there rather than left running forever (docs/nodes.md §9).
        # `taken` is a census hello_step took beside the loop; anybody else
        # takes one here, now.
        # A census of its own, here, while one hello_step asked for is still
        # being taken beside the loop: that one predates whatever this hello
        # follows (a job that removed a driver), so it is let go when it
        # lands and a fresh one taken, rather than said after this one and
        # putting back what the job took away.
        if taken is None and getattr(self, "census_thread", None) is not None \
                and self.census_thread.is_alive():
            self.census_stale = True
        watch = getattr(self, "statewatch", None)
        sent = watch.sent if watch is not None else 0
        c = taken if taken is not None else self.census_beating()
        # A part the watch sent while this census was being taken may be
        # newer than what the census read of it: said again after the hello.
        if taken is None and watch is not None and watch.sent != sent:
            watch.again()
        # This boot's public half and the seals here, in the census
        # the controller keeps of the node, while there are any.
        if isinstance(c, dict):
            ts = self.token_census()
            if ts:
                c["tokseal"] = ts
        with self.token_lock:
            st, r = self.ctl.call("hello", {"census": c,
                                            # Which node this is, for a controller that no
                                            # longer knows the token.
                                            "node": self.state.get("node_id", ""),
                                            "version": AGENT_VERSION,
                                            "digest": own_digest(),
                                            "running": self.running_ids(),
                                            "keep": self.keep_report(),
                                            # An update this node would not run and went
                                            # back from, until one it keeps.
                                            **({"back": back_note()} if back_note() else {}),
                                            # A fresh token each hello.
                                            "rotates": True}, timeout=30)
            if st == 200:
                self.take_token(r.get("token"))
        if st == 200:
            # The controller answered: an update on trial is kept.
            if not getattr(self, "hello_said", False) and trial_note() is not None and trial_passed():
                log("the updated agent reached its controller: it is kept")
            self.hello_at = time.monotonic()
            self.hello_said = True           # the first is said on the loop; the rest beside it
            self.poll = int(r.get("poll") or 25)
            self.shipped_named(r.get("agent"))
            # Where toolchains land, from the controller's catalog. Kept on the
            # record so a job started before the next hello still has it, and
            # only replaced when the controller has one: none (a catalog that
            # did not open) leaves this node its built-in answer.
            lay = r.get("layout")
            if isinstance(lay, list) and lay and lay != self.state.get("layout"):
                self.state["layout"] = lay
                save_state(self.state)
            # The idle rule for Claude sessions (the controller's idle.py),
            # kept in node.json so it is enforced here while the controller
            # is down. A node's sessions outlive a controller restart on
            # purpose; the rule about when they end must not.
            im = r.get("session_idle_minutes")
            if isinstance(im, int) and im >= 0 and im != self.state.get("session_idle_minutes"):
                self.state["session_idle_minutes"] = im
                save_state(self.state)
                log(f"sessions: idle rule is {im} minute(s)" if im else "sessions: no idle rule")
            # How many workers a test run here may use, kept in
            # node.json the same way; 0 is this machine's cores.
            tw = r.get("test_workers")
            if isinstance(tw, int) and tw >= 0 and tw != self.state.get("test_workers", 0):
                self.state["test_workers"] = tw
                save_state(self.state)
                log(f"tests: {tw} worker(s) per run" if tw else "tests: every core per run")
            # Fresh credentials for the Claude sessions alive here. A
            # session that is talking slides its own token forward on every
            # answer it gets; one sitting idle has nothing to slide it, and a
            # dead token is never renewed, which is what makes the life mean
            # anything for one that leaked. So the machine the session is on
            # keeps it, on the beat it already has.
            # Hosting only: kept in node.json, and the
            # session half stopped the moment it is said; nothing of a
            # session, a synced copy or bb runs here after.
            ho = bool(r.get("host_only"))
            if ho != bool(self.state.get("host_only")):
                self.state["host_only"] = ho
                save_state(self.state)
                log("hosting only: containers, and nothing of a space or a session" if ho
                    else "no longer hosting only")
                if ho:
                    self.session_stop()
            # Accounts as their own users: the controller's switch,
            # kept in node.json. When it moves the layout file and the sudo
            # rule are rewritten and the terminals open the other way from
            # then on; tmux sessions are untouched either way.
            # A move prepared on the controller: the new address
            # and this node's challenge, kept in node.json; when this
            # controller goes quiet or says it moved, the node knocks there.
            mv = r.get("move") if isinstance(r.get("move"), dict) else {}
            want = {"url": str(mv.get("url") or ""), "expect": str(mv.get("expect") or "")} if mv.get("url") and mv.get("expect") else None
            # ...and the new home's key, where the hello names it: this
            # hello came down the channel this node holds its controller to.
            if want and isinstance(mv.get("pin"), str) and KEY_PIN_WHOLE.fullmatch(mv["pin"]):
                want["pin"] = mv["pin"]
            if want != self.state.get("move"):
                if want:
                    self.state["move"] = want
                    log(f"a move is prepared: this controller goes to {want['url']}; this node knocks there when it goes quiet")
                else:
                    self.state.pop("move", None)
                save_state(self.state)
            au = bool(r.get("account_users"))
            if au != bool(self.state.get("account_users")):
                self.state["account_users"] = au
                save_state(self.state)
                log("accounts run as their own users" if au else "accounts run as the session account again")
                self.accounts_at = 0.0
                self.account_users_pass()
                self.refresh_session_tool()
                self.session_renew()
            # The accounts' SMB passwords on the controller's own machine,
            # imported into Samba once per change.
            if isinstance(r.get("smb_users"), list):
                self.smb_users_want(r["smb_users"])
                # ...and its shares as this agent writes them, once a start.
                self.shares_again_once()
            # What each added pack is configured with here: its env
            # written into the store for its verbs, once per change.
            if isinstance(r.get("pack_config"), list):
                self.pack_config_want(r["pack_config"])
            # ...and each account's own, into its home.
            if isinstance(r.get("pack_people"), list):
                self.pack_people_want(r["pack_people"])
            # Other disks and shares on the controller's own machine:
            # the record mounted and unmounted as it says.
            if isinstance(r.get("ext_mounts"), list):
                self.ext_mounts_want(r["ext_mounts"])
            # ...and the backups it copies, the record the job names a row of.
            if isinstance(r.get("store_backups"), list):
                self.backups_want(r["store_backups"])
            # ...and the passphrases of its encrypted pools,
            # kept in memory and every locked pool among them unlocked.
            if isinstance(r.get("pool_keys"), list):
                self.pool_keys_want(r["pool_keys"])
            # The coding agents' sign-ins sealed: the controller's
            # switch, and each account's X25519 public here,
            # kept in node.json. The format before's publics are not kept.
            ts = bool(r.get("token_seal"))
            pubs2 = r.get("token_pubs2") if isinstance(r.get("token_pubs2"), dict) else {}
            if ts != bool(self.state.get("token_seal")) or pubs2 != (self.state.get("token_pubs2") or {}) \
                    or "token_pubs" in self.state:
                with STATE_LOCK:
                    self.state["token_seal"], self.state["token_pubs2"] = ts, pubs2
                    self.state.pop("token_pubs", None)
                    save_state(self.state)
                if ts != bool(self.state.get("token_seal_said")):
                    self.state["token_seal_said"] = ts
                    log("the coding agents' sign-ins are kept sealed here" if ts else "sign-ins are no longer sealed here")
            self.keep_session_tokens(r.get("session_tokens") or [])
            # Whether each session here is kept to its own project's network,
            # and what each project owns here, kept in node.json so it
            # holds while the controller is down.
            # The FTPS servers for its projects' file access.
            ft = r.get("ftp")
            if isinstance(ft, list):
                self.ftp.want(ft)
            sn = session_net_kept(r.get("session_net"))
            if sn is not None and sn != self.state.get("session_net"):
                self.state["session_net"] = sn
                save_state(self.state)
            # Published ports bound to 127.0.0.1 by default: the
            # controller's switch, kept in node.json, and applied on every
            # hello rather than only when it moves: apply_ports_local writes
            # and restarts docker only when daemon.json differs, and an agent
            # that learned a second key met a switch already on and
            # never wrote it (a hosting node).
            # The journal kept across boots on a managed node.
            self.keep_journal()
            # ...and bubblewrap let make its sandbox where AppArmor holds it back.
            self.allow_bwrap()
            # ...and the files the node writes itself kept to their size.
            self.cap_logs()
            pl = r.get("ports_local")
            if isinstance(pl, bool):
                if pl != self.state.get("ports_local"):
                    # On before this agent kept whose the address is: AerieOS's.
                    if self.state.get("ports_local") and "ports_bound" not in self.state:
                        self.state["ports_bound"] = True
                    self.state["ports_local"] = pl
                    save_state(self.state)
                self.apply_ports_local(pl)
            n = r.get("node") or {}
            # The record the controller knows this machine by: another than
            # the one this agent enrolled as where a configuration restored
            # onto this machine took its own record back (move.carry_here).
            # Taken, so its stores and what it reports are that record's.
            if isinstance(n.get("id"), str) and re.fullmatch(r"n_[0-9a-f]{8}", n["id"]) and n["id"] != self.state.get("node_id"):
                with STATE_LOCK:
                    was, self.state["node_id"] = self.state.get("node_id"), n["id"]
                    save_state(self.state)
                log(f"the controller knows this machine as {n['id']} now (was {was}): this node is that record")
            # ...and again, a store the Nodes tab moved being made there too.
            use_scope((self.state.get("stores") or {}).get("toolchains") or "", self.state.get("node_id"))
            self.own_toolchains()
            # The row's capabilities are the controller's claim; the ones
            # this node ENFORCES are the ones it enrolled with, kept in
            # node.json. Logged when they differ so the disagreement is
            # visible on the box, and never silently adopted.
            claimed = set(n.get("capabilities") or [])
            held = set(self.state.get("capabilities") or [])
            # Once per process, not per hello: a node enrolled before the
            # controller stopped asking about capabilities has fewer than the
            # row claims, and saying so every ten minutes forever is noise
            # about a difference nothing acts on until a job requires one.
            if claimed - held and not self.warned_caps:
                self.warned_caps = True
                log(f"controller lists {', '.join(sorted(claimed - held))} "
                    "for this node; not enrolled for it here, and jobs "
                    "needing it will be refused. Re-enroll to adopt them.")
            log(f"hello: node {n.get('id')} ({n.get('name')}), state "
                f"{n.get('state')}, poll {self.poll}s")
            # The sessions this node runs use the bb the controller ships;
            # when that moves, fetch it and open terminals from it. The
            # running sessions are tmux's and are untouched; only the next
            # terminal runs the new bb-tty. Never fatal: the session
            # half must not take the job half down with it: a toolchain
            # store this process cannot write is a node with no sessions,
            # not a node with no agent.
            before = self.session_bundle
            # ...and a bundle this node refused is not fetched again while
            # this still names the same one (bundle()).
            self.bundle_named = r.get("bundle") or ""
            # ...and one refused that the controller no longer serves is no
            # longer said: the bundle named now is fetched below, and
            # refused or taken on its own.
            if REFUSED.get("digest") and self.bundle_named and REFUSED["digest"] != self.bundle_named:
                REFUSED.clear()
            self.session_try(r.get("bundle") or "")
            # The helper the new bundle carries goes in with the bundle. The
            # loop refreshes it before its hello and the bundle arrives after,
            # so it waited for the next hello: for ten minutes a session was
            # started by the new launcher under the old helper.
            if self.session_bundle != before:
                self.refresh_session_tool()
                self.refresh_virtiofsd_wrap()
            self.runner_sync()
            # The channel itself, last, once the bundle and root's tools
            # are the ones this controller ships: over TLS under the
            # controller's key where it names one (channel_move).
            self.channel_move(r.get("tls"))
            # A bundle that moved carries a catalog that may have moved with
            # it, and the census read that catalog before the fetch: one more
            # hello now, so the row does not show the old answer until the
            # next ten-minute one. Once: the second sees no move.
            if before and self.session_bundle != before and not getattr(self, "_rehello", False):
                self._rehello = True
                try:
                    log("bundle moved: a fresh census follows")
                    return self.hello()
                finally:
                    self._rehello = False
        # The first hello of a process says the toolchains as they were last
        # listed, so that it need not wait for each to be started once: the
        # store is read beside the loop now, and said.
        if st == 200 and listing_owed():
            self.hello_again("the toolchains were said as last listed", changed=False)
        return st, r

    def cap_logs(self):
        """The node's own log files kept bounded on every hello:
        the runners' in the data store, this agent's own output where it goes to a file (a
        guest's unit, OpenRC's), and each runner's _diag to its
        newest RUNNER_DIAG_KEEP."""
        data = (self.state.get("stores") or {}).get("data") or "/tmp"
        files = [os.path.join(data, "runner.log")]
        with contextlib.suppress(OSError):
            out = os.readlink("/proc/self/fd/1")
            if out.startswith("/") and os.path.isfile(out):
                files.append(out)
        cut = [f for f in files if cap_file(f)]
        # Each runner's _diag is the jobs account's, and pruned as it: a CI
        # job that made it a link had root delete through it.
        # Left as they are where this machine does not do that as the
        # account (fs_holds says why in the log): the hello goes on.
        trimmed = 0
        with contextlib.suppress(NotHeld), fs_holds(self.drop_privileges({})):
            trimmed = sum(prune_dir(os.path.join(d, "_diag"), RUNNER_DIAG_KEEP) for d, _ in runner_dirs())
        if cut or trimmed:
            log(f"logs: kept to size: {', '.join(os.path.basename(f) for f in cut) or 'nothing'} cut, "
                f"{trimmed} old runner diagnostics removed")

    def took_own_key(self, url, pin):
        """This machine's own controller presented the key its state came
        with: kept in node.json, said once."""
        with STATE_LOCK:
            if self.state.get("controller", "").rstrip("/") != url.rstrip("/") or self.state.get("pin") == pin:
                return
            self.state["pin"] = pin
            save_state(self.state)
        # A hello at once: the restored record it may be (the id the
        # hello names) and what it serves are the controller's to say now,
        # not ten minutes on.
        self.hello_at = 0
        log(f"this machine's own controller came back under the key its state carries ({pin[:19]}…): this node follows it")

    def reread_state(self):
        """node.json read again while the controller stays quiet: a follow
        run by hand wrote the new address and pin there, which this process
        holds a copy from before. True when it took a new controller."""
        try:
            fresh = load_state()
        except SystemExit:
            return False
        if not isinstance(fresh, dict) or not fresh.get("controller") or fresh.get("controller") == self.state.get("controller"):
            return False
        with STATE_LOCK:
            self.state["controller"] = fresh["controller"]
            if fresh.get("pin"):
                self.state["pin"] = fresh["pin"]
            self.state.pop("move", None)
        self.ctl = Controller(self.state["controller"], self.state["token"], self.state.get("pin", ""))
        self.quiet = 0
        self.hello_at = 0
        log(f"node.json names another controller: this node follows it to {self.state['controller']}")
        return True

    def move_hint(self, mv):
        """A move the controller names in its "moved" answer:
        kept in node.json when this node holds none, so a node that was
        off while the move was armed knocks like the others. True when it
        was taken."""
        if not isinstance(mv, dict) or not mv.get("url") or not mv.get("expect") or self.state.get("move"):
            return False
        # Made whole before it is in the record: a dump never meets it growing.
        move = {"url": str(mv["url"]), "expect": str(mv["expect"])}
        if isinstance(mv.get("pin"), str) and KEY_PIN_WHOLE.fullmatch(mv["pin"]):
            move["pin"] = mv["pin"]
        self.state["move"] = move
        save_state(self.state)
        log(f"the controller moved to {mv['url']} and handed this node its challenge: knocking there")
        return True

    def knock(self, url=""):
        """Knock on the controller a move named: the new
        address asked, with this node's own token, for the answer only a
        holder of the move key gives; right, this node re-adopts the
        controller there (its address and TLS pin taken, node.json written)
        and goes on as before; wrong or silent, it tries again next time."""
        ok, why = follow(self.state, url)
        if not ok:
            if why:
                log_once("knock", why)
            return False
        self.ctl = Controller(self.state["controller"], self.state["token"], self.state.get("pin", ""))
        self.quiet = 0
        self.hello_at = 0
        log(f"the controller moved: this node follows it to {self.state['controller']}")
        return True

    def _lan_bridge(self):
        from . import lanbridge
        from .osimage import os_release
        try:
            done, why = lanbridge.ensure(bool(os_release()))
        except Exception as e:  # noqa: BLE001 (a bridge that could not be made leaves the card as it was)
            done, why = False, f"{type(e).__name__}: {e}"
        self.state["lan_bridge"] = {"bridged": bool(done) or lanbridge.is_bridge(lanbridge.BRIDGE), "why": why[:200]}
        if done:
            self.hello_again("the LAN card is in a bridge now")

    def hello_again(self, why, changed=True):
        """Ask the loop for a fresh hello, saying why in the journal: a node
        was saying hello every hundred seconds with nothing in its log to
        say which of the dozen askers it was. `changed` is whether the
        machine is different from a moment ago (a job ended, a card was
        bridged): the census on its way then predates the ask and is taken
        again. An ask that changed nothing here (the controller wanting the
        state said again) has the one on its way said when it lands and one
        more taken after it: thrown away as stale, a controller asking once
        a minute of a node whose census takes longer than that (one that
        has just booted) had every census let go as it landed and none
        said, and no session started there for as long as it asked; and
        left to answer the ask alone, a census that had read the toolchains
        before the ask said nothing of what the ask was about. Either way
        the loop is woken: a census that landed after a job's own hello had
        set the clock waited there for the ten-minute hello to collect it,
        and a setting sent meanwhile waited with it."""
        if getattr(self, "census_asked", False):
            if changed:
                self.census_stale = True     # the one on its way predates this ask
            else:
                self.census_again = True     # ...said as it lands, and one more after it
        log(f"hello again: {why}")
        self.hello_at = 0

    def store_said(self, names):
        """After a job that changed the toolchain store: the store's part of
        the census said alone, before the job's end, and the whole census
        asked for beside the loop. True when the controller has it. The
        whole census was taken here, twice, before the job could end: over a
        minute on a busy node with the log finished and the row still
        running. A controller from before it took these keys alone does not
        say it heard them, and False has the job say hello as it did."""
        try:
            part = store_part(self.state, names)
        except Exception as e:                                   # noqa: BLE001 (the hello says it then)
            log(f"the store's part of the census could not be read: {type(e).__name__}: {e}")
            part = None
        # Asked for once the part is read, so the census it starts does not
        # hold the store's readings while this one waits for them, and before
        # the part is sent: a census on its way from before the job is let go
        # as it lands, where it would put the old store back over the part.
        self.hello_again("a toolchain job changed the store")
        if part is None:
            return False
        st, r = self.ctl.call("part", {"part": part}, timeout=30)
        return st == 200 and isinstance(r, dict) and "toolchain_versions" in (r.get("heard") or [])

    def running(self):
        with self.lock:
            return len(self.jobs)

    def running_ids(self):
        with self.lock:
            return sorted(self.jobs)

    def finished(self, job):
        with self.lock:
            self.jobs.pop(job.job["id"], None)
            go = getattr(self, "reexec_pending", False) and not self.jobs
        if go:
            self.reexec()

    def reexec_when_idle(self):
        """The new agent, once no job is running: one taken beside the update,
        after its busy check, was lost to an exec mid-way. Asked again
        by finished as each job ends."""
        with self.lock:
            busy = bool(self.jobs)
            self.reexec_pending = busy
        if busy:
            log("the new agent is installed; it starts once the running jobs end")
            return
        self.reexec()

    def trial_over(self):
        """The time an updated agent has to reach its controller is up
        (ten minutes): one that has not gives way to the
        agent before it, which the entry puts back as this process starts
        again. A controller that was away that long costs a press of Update
        agent; an agent that cannot reach it at all costs nothing more."""
        if getattr(self, "hello_said", False) or trial_note() is None:
            return
        why = f"ran {TRIAL_S // 60} minutes and never reached its controller"
        if not trial_give_way(why):
            return
        log(f"this updated agent {why}: giving way to the one before it")
        self.reexec()

    def cancel(self, ids):
        with self.lock:
            hit = [self.jobs[i] for i in ids if i in self.jobs]
        for j in hit:
            # Said once: the controller repeats a cancel on every poll until
            # the job has ended, and one stuck in a syscall wrote the line
            # dozens of times a second into the journal.
            if not getattr(j, "cancel_said", False):
                log(f"job {j.job['id']}: canceled by the controller")
                j.cancel_said = True
            j.cancel()

    def console_moved(self):
        """Whether what this machine's console said (the release key,
        unsigned builds, root commands) changed since the last turn. It is
        the census's, and the controller holds a root ask by it before a
        person is asked, so a change is told at the next turn rather than at
        the next hello up to ten minutes on. A file of a few
        hundred bytes, read once a turn; the first read is no change."""
        said_here = console_said()
        moved = said_here != getattr(self, "console_was", said_here)
        self.console_was = said_here
        return moved

    def loop(self):
        # An update on trial gets TRIAL_S to reach its controller.
        if trial_note() is not None:
            t = threading.Timer(TRIAL_S, self.trial_over)
            t.daemon = True
            t.start()
        # The hourly walk of the disks, on its own thread (storage.py).
        storage.start(lambda: self.state)
        # What is THIS process's to end, ended by it: a stop of the unit is
        # an update or a reboot, and the new agent opens its own terminals.
        # The tmux servers they attached do not: they are their own daemons,
        # the sessions are inside them, and a conversation should survive an
        # agent update.
        #
        # That was already the intent and systemd was undoing it: the default
        # KillMode=control-group takes every process in the cgroup after this
        # handler returns, tmux included, so Update agent ended every session
        # on the machine. The unit says KillMode=process now, which
        # means the jobs are this handler's to end too. With control-group
        # systemd was killing those, and leaving a build running while the
        # controller re-queues it is the one thing that change could have
        # cost.
        def bye(*_):
            with self.lock:
                running = list(self.jobs.values())
            for j in running:
                j.cancel()
            # Each job's end, said by this process before it goes: the job
            # threads die with it and the row read "lost: the agent
            # restarted" for a stop that was ordered. Best effort, a
            # few seconds each; a controller that is away hears it at the
            # next hello's reconcile instead.
            for j in running:
                # An uninstall's work IS this stop: done, not canceled.
                own = (j.job.get("spec") or {}).get("apply") == "uninstall"
                try:
                    self.ctl.call("result", {"job": j.job["id"],
                                             "state": "succeeded" if own else "canceled",
                                             "exit": 0 if own else None,
                                             "error": "" if own else "canceled: the agent was stopped",
                                             "outputs": []},
                                  timeout=5)
                except Exception as e:                               # noqa: BLE001
                    log(f"{j.job['id']}: could not say it was stopped: {e}")
            self.session_stop()
            self.runner_stop()
            self.ftp.stop_all()
            raise SystemExit(0)
        signal.signal(signal.SIGTERM, bye)
        # The session half first, so the first hello's census already says
        # it is up: the bundle fetch answers with its own digest, so nothing
        # from hello is needed to start. A controller that is down fails the
        # fetch and the hello alike, and the hello that eventually succeeds
        # starts the sessions then.
        self.refresh_session_tool()
        # The sign-ins' pass before anything here waits on the controller:
        # a refresh written while the agent before this one was
        # giving way is sealed now, not after the bundle and the first hello.
        turn_part({}, "tokens", self.token_pass_early)
        self.quiet_distro_ttyd()
        self.keep_sessions_through_restart()
        self.session_try()
        self.sessnet.start()
        # The LAN card in a bridge on AerieOS, once, at a boot: on a
        # thread of its own, since it waits up to a minute for the address.
        self.bridging = threading.Thread(target=self._lan_bridge, name="lanbridge", daemon=True)
        self.bridging.start()
        self.sesswatch.start()
        self.statewatch.start()
        self.wssync.start()
        self.claudesync.start()
        self.screen.start()
        test_lock_ready()
        # The other mounts on a thread of their own: a share that
        # stopped answering held the turn, and the work poll behind it, for
        # minutes at a time.
        self.ext_mounts_start()
        # A turn that raises is logged and the next one taken, never the end
        # of the agent: one exception left the process with no bye,
        # its running jobs orphaned and read lost, and a fault that came back
        # restarted it every five seconds with a census at each start.
        keep_turning(self.turns)

    def turns(self):
        """The agent's turns, one after another: a hello when one is due,
        the passes, the sample and the work poll, and what the poll hands
        back. loop() takes the next one up again when one raises."""
        delay = wdelay = 1
        refused_since = 0.0     # when the controller began refusing connections
        while True:
            # How long each part of a turn took before its poll: a job
            # queued while the agent is between polls waits for all of it,
            # and what the turn spends is said in the next heartbeat.
            turn = {}
            def timed(name, fn, *a, _turn=turn):
                return turn_part(_turn, name, fn, *a)
            turn_t0 = time.monotonic()
            # The sign-ins' pass ahead of a hello: the first one's
            # census is taken on the loop, a minute on a busy node, and a
            # controller that does not answer one sends the turn round again
            # before any pass below is reached. It keeps its own ten seconds,
            # so the one below runs only after a hello that took longer.
            timed("tokens", self.token_pass_early)
            if self.console_moved():
                self.hello_at = 0
            # The monotonic clock: a clock step killed a running job as timed
            # out and stopped hello for the size of the step. Zero
            # means due now, whichever clock.
            if not self.hello_at or time.monotonic() - self.hello_at > 600:
                self.refresh_session_tool()
                self.quiet_distro_ttyd()
                said = timed("hello", self.hello_step)
                # None: the census is on its way; the work poll below is the
                # heartbeat meanwhile, and the next turn of the loop asks again.
                st, r = said if said is not None else (200, {})
                if st == 410 and isinstance(r, dict) and r.get("moved"):
                    # The controller moved: knocked on at once,
                    # with the challenge its answer carries when this node
                    # never heard the move while it was armed.
                    self.move_hint(r.get("move"))
                    self.knock(r.get("to") or "")
                    continue
                if st != 200 and st != 401:
                    self.quiet += 1
                    if self.quiet >= 3 and self.state.get("move"):
                        self.knock()
                    elif self.quiet >= 3:
                        # No move known and the controller quiet: node.json
                        # may have been pointed elsewhere by hand (the
                        # follow verb), so it is read again.
                        self.reread_state()
                else:
                    self.quiet = 0
                if st == 401:
                    if self.token_back():
                        self.hello_again("the token before is tried")
                        continue
                    if r.get("error") == "unknown token" and self.recover_token():
                        self.hello_again("taken back by a restored controller")
                        continue
                    log(f"refused: {r.get('error')}; this node's credential "
                        "is no longer good. Re-enroll with a new token.")
                    time.sleep(300)
                    continue
                if st != 200:
                    log(f"controller not answering ({st} {r.get('error', '')}); "
                        f"retrying in {delay}s")
                    time.sleep(delay)
                    delay = min(delay * 2, 60)
                    continue
                # Only an answer resets the wait: a census still on its way
                # is not one, and reset here, a controller being rebuilt was
                # asked every second for minutes, a journal line each time.
                if said is not None:
                    delay = 1
            timed("session_check", self.session_check)
            timed("firewall_check", self.session_firewall_check)
            timed("account_users", self.account_users_pass)
            timed("array", self.array_pass)
            timed("adopted", self.adopt_pass)
            timed("hostid", self.hostid_pass)
            timed("os-trial", self.trial_pass)
            timed("pools-imported", self.pools_pass)
            timed("backup-dirs", self.backup_dirs_pass)
            timed("spindown", self.spindown_pass)
            timed("tokens", self.token_pass)
            timed("idle_reap", self.session_idle_reap)
            timed("runner_check", self.runner_check)
            n = self.running()
            # The controller counts what is running here from its own rows
            # and wakes a held poll when a job ends, so the poll is held at
            # full length whether or not anything is running. The count in
            # the sample is for the row's numbers, not for placement.
            # ...except while a hello asked for again has its census on the
            # way: the poll is held short, so the hello is said within
            # seconds of the census landing and not a whole poll after it,
            # which is what the retry a refusal asked for is waiting on.
            wait = min(self.poll, 3) if getattr(self, "census_asked", False) else self.poll
            sample = timed("sample", self.sampler.sample, self.state, n) or {}
            # The sessions this node runs ride the heartbeat (roadmap #24),
            # so the dashboard's Sessions card lists them beside its own.
            if self.session_up:
                sample["sessions"] = timed("sessions", self.sessions_now)
            # ...and the ports its containers publish, for other nodes'
            # sessions of the same project.
            pub = timed("published", self.published_now)
            if pub is not None:
                sample["published"] = pub
            # ...and a fingerprint of its containers, for the Containers
            # page to re-read on when one changes outside AerieOS.
            dig = timed("containers", self.containers_now)
            if dig is not None:
                sample["ctr_digest"] = dig
            # ...and what each running container uses, once a minute, for
            # its hour on the controller.
            ctr = timed("stats", self.stats_now)
            if ctr is not None:
                sample["ctr_stats"] = ctr
            # ...and the sessions a controller outage held, for the bell's
            # "stopped by the update" once it answers again.
            sample["held"] = timed("held", self.held_now)
            # ...and what each account here is signed in to Claude as, on its
            # own slower clock, so the controller's record is true without a
            # session having to run. Absent from most heartbeats,
            # which the controller reads as "no news" rather than as none.
            logins = timed("logins", self.logins_now)
            if logins is not None:
                sample["logins"] = logins
            # ...and each synced project's state here.
            synced = timed("sync", self.wssync.status)
            if synced is not None:
                sample["sync"] = synced
            # ...and, leaving it, what is still to go up; and the last
            # clean-up's answer, until the controller has read it.
            drain = timed("sync_drain", self.wssync.drain)
            if drain is not None:
                sample["sync_drain"] = drain
            if self.wssync.clean_ask and (self.wssync.done() or {}).get("token") == self.wssync.clean_ask:
                sample["sync_clean"] = self.wssync.done()
            # ...the last turn's, whole, kept for the next heartbeat.
            if getattr(self, "turn_ms", None):
                sample["turn_ms"] = self.turn_ms
            turn["total"] = int((time.monotonic() - turn_t0) * 1000)
            self.turn_ms = turn
            st, r = self.ctl.call("work", {"sample": sample, "running": n, "wait": wait},
                                  timeout=wait + 15)
            if st in (200, 204):
                wdelay = 1
                refused_since = 0.0
            if st == 204:
                continue
            if st == 200 and r.get("cancel"):
                # Not a job: the ids of jobs here the operator has stopped.
                self.cancel([str(i) for i in r["cancel"]])
                continue
            if st == 200 and r.get("kill_sessions"):
                # ...or sessions here the operator ended from the Sessions
                # card: the session account's tmux is only reachable as it.
                ages = r.get("kill_ages") if isinstance(r.get("kill_ages"), dict) else {}
                self.kill_sessions([str(x) for x in r["kill_sessions"]], ages=ages)
                continue
            if st == 200 and r.get("tmux"):
                # ...or keys for a session here: the phone keyboard's row,
                # a console's line, a macro: typed into the pane as the
                # dashboard would type them into its own tmux.
                self.tmux_ops(r["tmux"] if isinstance(r["tmux"], list) else [])
                continue
            if st == 200 and r.get("sync"):
                # ...or synced projects that moved: the sync thread asks
                # what changed now rather than at its next look.
                self.wssync.nudge(r["sync"] if isinstance(r["sync"], dict) else {})
                continue
            if st == 200 and r.get("hello"):
                # The controller refused something on the strength of a
                # census that may have gone stale. The census rides hello
                # every ten minutes, which is fine for a display and too
                # coarse for a gate. Say it again now, so the retry the
                # operator is about to make reasons about this machine as it
                # is rather than as it was. Logged, so a controller asking
                # every minute is on the box's own record.
                self.hello_again("the controller asked for a fresh census", changed=False)
                continue
            if st == 200 and r.get("console_close"):
                # ...or setup has ended on a machine whose screen still
                # takes admin with no password.
                self.console_close()
                continue
            if st == 200 and r.get("id"):
                self.take(r)
                continue
            if st == 401:
                if self.token_back():
                    self.hello_again("the token before is tried")
                    continue
                if r.get("error") == "unknown token" and self.recover_token():
                    self.hello_again("taken back by a restored controller")
                    continue
                log(f"refused: {r.get('error')}; re-enroll with a new token")
                self.hello_again("the work poll was refused")
                time.sleep(300)
                continue
            # Its own backoff, reset only by a work poll that worked: shared
            # with hello's, every successful census reset it, and a
            # controller refusing work was asked again at once each time.
            log_once("work-poll", f"work: {st} {r.get('error', '')}; retrying, every {wdelay}s at most")
            # A fresh census for a controller that answered and refused; one
            # that did not answer at all (0) has nobody to hear it.
            if st:
                self.hello_again(f"the work poll failed ({st})")
            time.sleep(wdelay)
            # A controller that refuses the connection, or a proxy in front
            # of it saying it is down, is a controller restarting (an update
            # takes a minute): asked again every few seconds for its first
            # ten minutes, so the node is back within seconds of it rather
            # than up to a minute after and read as quiet meanwhile.
            # Anything else, and a controller gone longer, backs off to a
            # minute as before.
            down = (st == 0 and bool(RESTARTING.search(str(r.get("error") or "")))) or st in (502, 503, 530)
            if down and not refused_since:
                refused_since = time.monotonic()
            elif not down:
                refused_since = 0.0
            soon = down and time.monotonic() - refused_since < 600
            wdelay = min(wdelay * 2, 4 if soon else 60)

    def take(self, job):
        with self.lock:
            if job["id"] in self.jobs:
                return
            j = Job(self, job)
            self.jobs[job["id"]] = j
        log(f"job {job['id']}: {job.get('type')} "
            f"{' '.join((job.get('spec') or {}).get('argv') or [])[:80]}")
        j.start()

    # -- the channel over TLS, under the controller's key ----------------------
    def channel_move(self, named):
        """This node's channel taken to TLS under the controller's key, by
        itself: `named` is what the controller's hello says of its TLS,
        {"pin": the pin of its own key}. A node on plain http asks the same
        address over https, with that pin, whether it is this node's
        controller (its own `beat`, with its token): answered, the address
        and the pin are kept in node.json and used from here on, and
        nothing here ever writes http back. A node already on https that
        pinned the certificate itself moves its pin to the key when the
        certificate it just met is over the key named, which is the same
        trust said so that a renewal passes. Not answered (a proxy in
        front that speaks only http to the controller, a port that does
        not pass TLS), the node stays as it is and says why in its census.
        Nothing moves for a node reached through a public hostname, whose
        certificate is the name's and is checked by the system's
        authorities. Whether it moved."""
        pin = named.get("pin") if isinstance(named, dict) else ""
        if not isinstance(pin, str) or not re.fullmatch(re.escape(KEY_PIN) + r"[A-Za-z0-9+/]{43}=", pin):
            CHANNEL.clear()
            return False
        if self.ctl.pin == Controller.CA or self.state.get("reach") == "public" or self.ctl.pin == pin:
            CHANNEL.clear()
            return False
        if self.ctl.scheme == "https":
            CHANNEL.clear()
            # The certificate pinned is over the key named: the key is pinned
            # in its place, so the controller's next certificate passes.
            if self.ctl.pin.startswith("sha256:") and getattr(self.ctl, "seen_key", "") == pin:
                return self.channel_keep(self.ctl.url, pin, "the controller's key is pinned in place of its certificate: "
                                                            "a renewed certificate over the same key is taken")
            return False
        url = "https://" + self.ctl.url.split("://", 1)[1]
        probe = Controller(url, self.state.get("token") or "", pin)
        st, r = probe.call("beat", {}, timeout=10)
        if st != 200:
            why = "its controller's address does not answer over TLS" if st == 0 else f"its controller answered {st} over TLS"
            CHANNEL.update(why=why)
            log_once("channel", f"the channel stays plain http: {url} did not answer as this node's controller under the "
                                f"key it names ({(r or {}).get('error') or st}); asked again at the next hello")
            return False
        CHANNEL.clear()
        return self.channel_keep(url, pin, f"this node's channel is {url} now, under the controller's key: "
                                           "it does not go back to plain http by itself")

    def channel_keep(self, url, pin, words):
        """The controller's address and pin written into node.json and used
        from here on, and handed to what starts a session's terminal (its
        environment, bb-session's layout file, the console shell's
        profile), so a session dials as the agent does."""
        self.state.update({"controller": url, "pin": pin, "scheme": "https"})
        save_state(self.state)
        self.ctl = Controller(url, self.state.get("token") or "", pin)
        log(words)
        for kind in (getattr(self, "term_kinds", None) or {}).values():
            if isinstance(kind.get("env"), dict) and "AERIE_CONTROLLER" in kind["env"]:
                kind["env"].update({"AERIE_CONTROLLER": self.ctl.url, "AERIE_CONTROLLER_PIN": pin})
        # Each never fatal: a file that could not be rewritten now is
        # rewritten at the next hello or the next start.
        for step in (self.tty_env_write, self.refresh_session_tool, self.write_session_profile):
            try:
                step()
            except Exception as e:  # noqa: BLE001 (the channel moved; what follows it is retried)
                log(f"the channel moved, and {step.__name__} did not follow it yet: {type(e).__name__}: {e}")
        self.hello_again("the channel to the controller moved to TLS")
        return True

    def shipped_named(self, named):
        """What a hello's answer says of the agent its controller ships,
        kept for the update that follows: its digest, the release's
        signature over it, the release keys the build names, and the
        release key's own word for its spare where the build carries one.
        A node that holds that key and no spare pins the spare here, on
        the hello itself, and says hello again so its row reads it."""
        named = named if isinstance(named, dict) else {}
        self.controller_digest = named.get("digest") or ""
        self.controller_sig = named.get("sig") or ""
        self.controller_keys = named.get("release_keys") or []
        self.controller_spare = named.get("release_spare_sig")
        if self.take_spare(self.controller_spare):
            self.hello_again("the release key's spare was pinned")

    def take_spare(self, said, job=None):
        """The release key's spare pinned here on the release key's own
        word for it (release.spare_pin): `said` is the statement a release's
        build signed with the key this node pinned, as the controller's
        hello or an update's spec carries it. Read against the file, which
        the console writes, and written under its lock (pin_spare). Said
        once, in this node's log and in `job`'s where one asked; whether
        the spare was pinned. A statement that pins nothing says nothing: a
        build with none, a node that has a spare, one that pinned no key or
        chose to pin none, and a statement under any other key."""
        from . import release
        if not isinstance(said, dict):
            return False
        try:
            trust = load_state()
        except SystemExit:
            return False
        key = release.spare_pin(trust, said)
        if not key:
            return False
        first = release.pinned(trust)
        try:
            if not pin_spare(first, key):
                return False
        except (OSError, ValueError) as e:
            log_once("spare-pin", f"the release key's spare could not be pinned here ({e}); it is tried again at the next hello")
            return False
        words = (f"pinned the release key's spare ({key[:16]}…), named by the release key this node pinned ({first[:16]}…): "
                 "from here this node takes updates signed by either")
        log(words)
        if job is not None:
            job.say(words + "\n")
        return True

    # -- self-update (door 4) ------------------------------------------------
    def self_update(self, job, spec):
        want = spec.get("digest") or self.controller_digest
        # A job is passed over only when it is stuck: its work has ended and
        # it is only posting its end, AND the controller has it as finished
        # or dropped (spec "settled"). One like that blocked the update
        # that was the only way to unstick it. A job still working is never
        # left behind, whatever the controller says. The rest are named, so
        # one is seen rather than guessed at.
        settled = set(spec.get("settled") or [])
        with self.lock:
            held = dict(self.jobs)
        others = sorted(i for i, j in held.items() if i != job.job["id"]
                        and not (i in settled and getattr(j, "reporting", False)))
        if others:
            # What each one is doing, said in the job's error as well as its
            # log, so the failure the bell shows names what held it.
            def what(i):
                j = getattr(held[i], "job", None) or {}
                sp = j.get("spec") or {}
                doing = sp.get("apply") or sp.get("action") or sp.get("name") \
                    or os.path.basename(str((sp.get("argv") or [""])[0] or ""))
                return f"{i} ({j.get('type') or 'exec'}{': ' + str(doing)[:40] if doing else ''})"
            job.why = f"busy with {', '.join(what(i) for i in others)}: not retried; press Update agent again when they finish"
            job.say(job.why + "\n")
            return "failed", 75
        # Not while the LAN card is being put in a bridge: a re-exec
        # mid-way left the files written and neither confirmed nor put back
        # (walked on the 4951 stick: the controller's update came a second in).
        br = getattr(self, "bridging", None)
        if br is not None and br.is_alive():
            job.say("waiting for the LAN bridge to be confirmed or put back first\n")
            br.join(timeout=150)
        st, body = self.ctl.call("download", None, timeout=60, method="GET", raw=True)
        if st != 200:
            job.say(f"download failed: {st}\n")
            return "failed", 69
        got = "sha256:" + hashlib.sha256(body).hexdigest()
        if want and got != want:
            job.say(f"digest mismatch: wanted {want[:19]}…, got {got[:19]}…\n")
            return "failed", 65
        if got == own_digest():
            job.say("already current\n")
            return "succeeded", 0
        # AerieOS's own release, where this node pinned its key (release.py):
        # the digest above is the controller's word, the signature is not.
        # Read from the file, which the console writes, not this process's copy.
        from . import release
        # The spare first, where the update names it under the key pinned
        # here: the update is then judged by both.
        self.take_spare(spec.get("release_spare_sig") or getattr(self, "controller_spare", None), job)
        try:
            trust = load_state()
        except SystemExit:
            trust = self.state
        sig = spec.get("sig") or getattr(self, "controller_sig", "")
        # The release keys the controller's build carries, named beside the
        # update: read only by a node that trusts no key, which pins them
        # when this update's signature is under one (release.first_pin).
        named = spec.get("release_keys") or getattr(self, "controller_keys", None)
        ok, said = release.may_install(trust, got, sig, named, body)
        if said:
            job.say(said + "\n")
        if not ok:
            # The job's error is the cause alone, one phrase: a page draws
            # a row from it. The whole of it is in the job's log above and
            # in this node's own.
            job.why = getattr(said, "cause", "") or said
            log(f"the agent update {got[:19]}… was not installed. {said}")
            return "failed", 77
        pin = release.first_pin(trust, got, sig, named)
        # One this node already went back from is not taken again by itself:
        # Update agent, a person's press, asks again.
        went = back_note()
        if went and went["digest"] == got and not spec.get("again"):
            job.why = (f"this node went back from this build already ({went['why'] or 'it did not start here'}): "
                       "press Update agent to try it again")
            job.say(job.why + "\n")
            return "failed", 79
        me = own_path()
        tmp = me + ".new"
        with open(tmp, "wb") as f:
            f.write(body)
        os.chmod(tmp, 0o755)
        # The new file asked to load itself here, before it is the one this
        # node runs: one that cannot, or that has no way to be asked,
        # is never installed, since nothing would put the old one back.
        ok, said = selfcheck(tmp)
        if not ok:
            with contextlib.suppress(OSError):
                os.unlink(tmp)
            # One that would refuse the work this one does (base.fs_holds) is
            # kept off this node the same way: said as that, its why on a
            # line of its own and in the log.
            fs = ok is False and FS_REFUSED in said
            job.why = ("the new agent cannot check itself here, so it was not installed" if ok is None
                       else f"{FS_REFUSED}, so the new agent was not installed" if fs
                       else f"the new agent does not start on this node, so it was not installed: {said}")
            if fs:
                job.say(said + "\n")
            job.say(job.why + "\n")
            log(f"the agent update {got[:19]}… was not installed: {said if fs else job.why}")
            return "failed", 78
        # ...and the file it replaces kept beside it, with the note that the
        # new one is on trial: the entry puts the old one back when the new
        # one cannot be loaded or never reaches its controller.
        try:
            shutil.copy2(me, me + ".prev.w")
            os.replace(me + ".prev.w", me + ".prev")
            trial_begin(got, own_digest())
        except OSError as e:
            for x in (tmp, me + ".prev.w"):
                with contextlib.suppress(OSError):
                    os.unlink(x)
            job.why = f"the agent this would replace could not be kept beside it ({e}), so nothing was installed"
            job.say(job.why + "\n")
            return "failed", 73
        job.say(said + "\n")
        # A node that trusted no key pins the release's on this, its first
        # signed update, as the last thing before the file is the one it
        # runs: a pin that cannot be written installs nothing, and takes
        # the trial's note with it, since the agent here is still the old one.
        if pin:
            def undo(why, code):
                for x in (tmp, me + ".trial"):
                    with contextlib.suppress(OSError):
                        os.unlink(x)
                job.why = getattr(why, "cause", "") or why
                job.say(why + "\n")
                return "failed", code
            try:
                pinned = pin_release(pin)
            except (OSError, ValueError) as e:
                return undo(f"AerieOS's release key could not be pinned here ({e}), so nothing was installed", 73)
            if pinned:
                said = (f"pinned AerieOS's release key on this first signed update ({pin[0][:16]}…)"
                        ": from here this node takes only agent updates signed by it")
                job.say(said + "\n")
                log(said)
                # ...and its spare, where the update carries the pinned
                # key's own statement of one: the one way a spare is taken.
                self.take_spare(spec.get("release_spare_sig") or getattr(self, "controller_spare", None), job)
            else:
                # A person pinned or added a key at the console while this
                # was checked, or chose there to pin none: theirs stands,
                # and the update is theirs to judge.
                try:
                    trust = load_state()
                except SystemExit:
                    trust = self.state
                allowed, said = release.may_install(trust, got, sig, named, body)
                if not allowed:
                    return undo(said, 77)
                job.say(said + "\n")
        os.replace(tmp, me)
        # Only a file actually installed restarts the agent: "already current"
        # above did too, and a second update queued behind the first ended
        # the rebuild taken beside it.
        job.installed = True
        job.say(f"installed {got[:19]}…; restarting once nothing else runs\n")
        return "succeeded", 0

    def _run_as(self, job, who, cwd, argv, secret_env=None):
        """One command as the enrolled account, in the runner's directory,
        its output into the log. config.sh refuses to run as root. A token
        goes in `secret_env`, never in `argv`, which any account on the
        machine reads in /proc for as long as the command runs."""
        job.say("$ " + " ".join(argv) + "".join(f" ({k} set)" for k in secret_env or {}) + "\n")
        env = {"PATH": os.environ.get("PATH", "/usr/local/bin:/usr/bin:/bin"), "LANG": "C.UTF-8",
               "HOME": cwd, **(secret_env or {})}
        who2 = dict(who)
        if who:
            import pwd
            with contextlib.suppress(KeyError):
                env["HOME"] = pwd.getpwuid(who["user"]).pw_dir
        try:
            p = subprocess.run(argv, cwd=cwd, env=env, stdout=subprocess.PIPE,
                               stderr=subprocess.STDOUT, timeout=600, check=False, **who2)
        except (OSError, subprocess.SubprocessError) as e:
            job.say(f"{argv[0]}: {e}\n")
            return 1
        for line in p.stdout.decode("utf-8", "replace").splitlines():
            if line.strip():
                job.say(line + "\n")
        return p.returncode

    def reexec(self):
        # The sessions are tmux's and stay; the new agent opens terminals
        # from the bundle that is current, which is the point of updating.
        self.session_stop()
        # The file-access servers are this process's, and an exec keeps its
        # pid, so a bb-ftpd left running never sees its parent go: it held
        # the port, refused every login with nobody left to ask, and the new
        # agent's own could not bind it.
        self.ftp.stop_all()
        log("re-executing the new agent")
        if _COV_OUT:
            _cov_write()        # an exec runs no exit hook, and this process's counts are its own
        os.execv(sys.executable, [sys.executable, own_path(), "run"])
