"""A job: one piece of work the controller sent, run on its own thread."""
import collections
import contextlib
import json
import os
import pty
import re
import select
import shutil
import subprocess
import threading
import time
import traceback
import urllib.request

from . import http80
from . import legacy
from . import names
from .base import ROOT_BUNDLE_DIR, NotHeld, agent_signins, fs_holds, log, oom_first, open_dir, root_docker_env, unnamed_agent
from .toolchains import sdk_env, store_changing


# ---------------------------------------------------------------------------
# jobs

def pump(job, stream, keep_blank=True):
    """Read a child's output into a job's log on a thread of its own, and
    return the thread. The one reader every job uses
    (four had diverged): lines split on newlines, a line a meter redrew in
    place kept as the frame it ended on, and a meter that never prints a
    newline posted as its last frame once it passes 64 kB, rather than
    held in memory until the child exits."""
    def run():
        buf = b""
        try:
            while True:
                chunk = os.read(stream.fileno(), 65536)
                if not chunk:
                    break
                buf += chunk
                while b"\n" in buf:
                    line, buf = buf.split(b"\n", 1)
                    text = _last_frame(line.decode("utf-8", "replace") + "\n")
                    if keep_blank or text.strip():
                        job.say(text)
                if len(buf) > 65536:
                    text = _last_frame(buf.decode("utf-8", "replace"))
                    buf = b""
                    if text.strip():
                        job.say(text + "\n")
            if buf:
                text = _last_frame(buf.decode("utf-8", "replace"))
                if keep_blank or text.strip():
                    job.say(text + "\n")
        except (OSError, ValueError):
            pass                      # the pipe went with the process
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


# How long a job's output is still waited on once its process and everything
# left in its group have ended.
TAIL_S = 10


def _group_alive(pgid):
    """Whether any process is left in the group a job's process led (each is
    started with start_new_session, so its pid is its group's id)."""
    try:
        os.killpg(pgid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True                   # there, and not ours to signal


def watched(job, p, timeout, keep_blank=True, late="timed out after {n}s, killing it"):
    """A job's child, started, seen to its end; answers (its exit code,
    whether it was killed at its deadline, whether the job was stopped).

    The one loop every runner of a child uses (the job's command, a system
    step, a command as root, an agent's installer), which each wrote out and
    which were mended four at a time: its output is read on a thread of its
    own (pump) while this one posts the log on a clock, so a child that
    prints a line and then works in silence has the line posted and a cancel
    sent on the log's reply can arrive; at `timeout` seconds it says `late`
    and its whole group is killed; and a child that has exited while
    something it started still holds its output is not waited on for good
    (left_holding). `job` may be a stand-in that cannot post, be canceled or
    hold a process (a check's, a test's): what it lacks is skipped."""
    flush = getattr(job, "flush", None) or (lambda: True)
    stopped = lambda: bool(getattr(job, "canceled", False))  # noqa: E731
    with contextlib.suppress(AttributeError):
        job.proc = p
    if stopped():                         # asked to stop while it was starting
        Job._kill(p)
    reader = pump(job, p.stdout, keep_blank=keep_blank)
    deadline, killed, emptied = time.monotonic() + timeout, False, [None]
    while reader.is_alive():
        reader.join(0.5)
        if getattr(job, "pending", None):
            flush()
        if time.monotonic() > deadline and not killed:
            job.say(late.format(n=int(timeout)) + "\n")
            Job._kill(p)
            killed = True
        if left_holding(job, p, emptied):
            break
    code = p.wait()
    with contextlib.suppress(OSError):
        p.stdout.close()
    with contextlib.suppress(AttributeError):
        job.proc = None
    return code, killed, stopped()


def left_holding(job, p, since):
    """Whether to stop waiting for a job's output. The loops that run
    a job wait for its pipe to close, which a process that left the job's
    group (setsid) can hold for ever after the job's own process and the
    rest of its group have ended, or been killed at the timeout: the job
    stayed running and held every update of this agent as busy. True once
    the process has ended, nothing is left in its group, and TAIL_S has
    passed with the pipe still open, said in the job's log. `since` is the
    caller's one-item list, the moment the group was first found empty.
    A group with anything still in it is the job's own work, waited for as
    before, up to the job's timeout."""
    if p.poll() is None or _group_alive(p.pid):
        since[0] = None
        return False
    if since[0] is None:
        since[0] = time.monotonic()
        return False
    if time.monotonic() - since[0] < TAIL_S:
        return False
    job.say("its output is still held open by a process that left its group; not waited for\n")
    return True


def _last_frame(line):
    """A line a progress meter redrew in place (frames joined by carriage
    returns) as the frame it ended on. Every frame used to go into the log:
    sdkmanager's unzip meter was most of a toolchain job's 60 kB, and the
    lines worth reading were lost among them."""
    if "\r" not in line:
        return line
    end = "\n" if line.endswith("\n") else ""
    frames = [f for f in line.rstrip("\n").split("\r") if f.strip()]
    return (frames[-1].rstrip() if frames else "") + end

def spec_env(spec, by_root=False):
    """What a job's spec adds to its environment: its `env`, and its
    `secret_env` (a deploy's cluster token and registry password),
    which the controller keeps from every reader of the job and drops from
    its row when the job ends, and which nothing here says. A job run by the
    root agent takes neither PATH nor a loader variable from either."""
    out = {}
    for part in ("env", "secret_env"):
        got = spec.get(part) if isinstance(spec, dict) else None
        for k, v in (got if isinstance(got, dict) else {}).items():
            if by_root and (str(k) == "PATH" or str(k).startswith("LD_")):
                continue
            out[str(k)] = str(v)
    return out



def link_input(cwd, name, dest, who):
    """A job's fetched input, kept in its account's own folder, linked at
    its name in the job's folder. As the job's account, like the fetch: by
    its path as root, a job's folder the account had made a link had root
    remove an entry where it led and put a link in its place. Where the
    machine cannot act as the account, there is no link (and there was no
    fetch either: that one says so)."""
    link = os.path.join(cwd, name)
    with contextlib.suppress(OSError, NotHeld), fs_holds(who):
        if os.path.lexists(link):
            os.remove(link)
        os.symlink(dest, link)


def stamp_used(cache):
    """A project's cache marked as used now, which the room keeper's prune
    by age reads (cache_clear's older_days): a directory's own mtime moves
    only when an entry is added, not when a build reads what is there. The
    stamp is in a folder the job's account writes, so it is opened there by
    the folder itself and through no link at its name: by its path, root
    made an empty file, or moved a file's time, wherever a link the account
    had left there led."""
    with contextlib.suppress(OSError):
        at = open_dir(cache)
        try:
            fd = os.open(".used", os.O_WRONLY | os.O_CREAT | os.O_NOFOLLOW, 0o644, dir_fd=at)
            try:
                os.utime(fd)
            finally:
                os.close(fd)
        finally:
            os.close(at)


class Job(threading.Thread):
    """One job, on its own thread, reporting as it goes.

    Output is posted in batches by sequence number; a batch the controller
    did not acknowledge stays in `pending` and goes with the next one, so
    nothing is lost across a controller restart and nothing is doubled (the
    controller drops a sequence it already has). The result is retried with
    backoff until acknowledged: this thread is the record of the job until
    the controller has it.
    """

    def __init__(self, agent, job):
        super().__init__(daemon=True, name=job["id"])
        self.agent, self.job = agent, job
        # The lines not yet sent, oldest first, and how many bytes they are:
        # counted as they come and go. Summed again on every line, a job that
        # printed faster than it could send took seconds a line, with the
        # lock held against the heartbeat (20,000 unsent lines: 7.6 s).
        self.pending, self.seq, self.held = collections.deque(), 0, 0
        self.lock = threading.Lock()
        # A cancel is a fact about the job on the controller's row, and it
        # reaches here two ways: named in a work reply, or as `cancel: true`
        # on the reply to a log post. Either sets this; the child is killed
        # from the exec loop, and the result says "canceled" rather than
        # "failed" so the row does not read as the command's own fault.
        self.canceled = False
        self.proc = None
        # True once the work has ended and only its end is left to post: the
        # one state in which an update may leave the job behind.
        self.reporting = False
        self.refused = 0         # the status of the last log post not taken
        self.outputs = []        # what the job left behind, for the result
        self.pending_step = ""   # the word for the row, sent with the next log
        # The write end of this job's pty, for a job that needs one. Only a
        # conversation does: `claude auth login` prints a URL and waits for a
        # code, and a pipe would leave the prompt sitting in a buffer nobody
        # ever sees. None for every other job, and the log loop checks.
        self.tty = None

    def cancel(self):
        self.canceled = True
        p = self.proc
        if p is not None and p.poll() is None:
            # On a thread of its own: the kill now waits for the child's
            # cleanup, and a cancel arrives on the agent's main loop.
            threading.Thread(target=self._kill, args=(p,), daemon=True).start()

    def step(self, name):
        """What this job is doing now, for the row. Rides the next log post
        rather than taking a verb of its own, since the agent is already talking
        to the controller every half second while a job runs."""
        with self.lock:
            self.pending_step = str(name)[:60]

    # What a job may hold unsent while the controller is unreachable: past
    # this the oldest goes, and one line says how much (a chatty build
    # grew the agent without limit).
    PENDING_CAP = 8 * 1024 * 1024

    def say(self, text):
        # One line that alone exceeds a body would be refused forever, and
        # everything behind it with it; split rather than let that happen.
        with self.lock:
            for i in range(0, len(text), 32 * 1024):
                self.seq += 1
                self.pending.append({"seq": self.seq, "chunk": text[i:i + 32 * 1024]})
            self.held += len(text)
            if self.held > self.PENDING_CAP:
                dropped, at = 0, None
                while self.pending and self.held > self.PENDING_CAP // 2:
                    gone = self.pending.popleft()
                    at = gone["seq"] if at is None else at
                    dropped += len(gone["chunk"])
                    self.held -= len(gone["chunk"])
                # At the seq of the first chunk that went, which the
                # controller orders by: with a new one it read as after the
                # chunks that were kept, not where the gap is.
                note = (f"[{dropped} bytes of output dropped here: "
                        "the controller was unreachable and this job kept talking]\n")
                self.pending.appendleft({"seq": at, "chunk": note})
                self.held += len(note)

    BATCH = 40 * 1024      # under the controller's 64KB body cap, with headroom
    # How long a job's end may be refused by a controller that is answering
    # before the job is dropped: half an hour of retries at a minute apart.
    REPORT_GIVE_UP_S = 30 * 60

    def flush(self, keepalive=False):
        """Post what is pending, in bodies the controller will accept. A job
        that ran on while the controller was down can have megabytes waiting;
        they go in order, a slice at a time, and stop at the first refusal.

        `keepalive` posts even with nothing pending: the reply to a log post
        is the one channel the controller has INTO a running job (its
        cancel, a sign-in's code), and a flow waiting silently at a prompt
        would otherwise never hear it (16 Sep)."""
        while True:
            with self.lock:
                batch, size = [], 0
                # Measured as the body will be sent, and stopped BEFORE a
                # chunk that would carry it past the batch: a post over the
                # controller's cap was refused forever.
                while self.pending:
                    more = len(json.dumps(self.pending[0]["chunk"]))
                    if batch and size + more > self.BATCH:
                        break
                    batch.append(self.pending.popleft())
                    self.held -= len(batch[-1]["chunk"])
                    size += more
            if not batch:
                with self.lock:
                    step, self.pending_step = self.pending_step, ""
                if step or keepalive:
                    body = {"job": self.job["id"], "chunks": []}
                    if step:
                        body["step"] = step
                    st, r = self.agent.ctl.call("log", body, timeout=20)
                    if st == 200:
                        self._answered(r)
                return True
            with self.lock:
                step, self.pending_step = self.pending_step, ""
            body = {"job": self.job["id"], "chunks": batch}
            if step:
                body["step"] = step
            st, r = self.agent.ctl.call("log", body, timeout=20)
            # Refused for good (a job the controller no longer has, or not
            # this node's): the result loop posts only after a flush that
            # worked, so keeping these retried the job in this agent's count
            # forever, and every self-update failed "busy". Dropped,
            # and the result goes on to be refused in its turn. Not a 401:
            # that is the token, which the loop mends at its next poll (the
            # one before tried, or this node taken back), so the log is kept
            # and posted again with the mended one.
            if st in (400, 403, 404, 413):
                with self.lock:
                    left = len(self.pending)
                    self.pending.clear()
                    self.held = 0
                log(f"{self.job['id']}: log refused ({st}); dropping {len(batch) + left} chunk(s)")
                return True
            if st != 200:
                with self.lock:
                    self.pending.extendleft(reversed(batch))
                    self.held += sum(len(c["chunk"]) for c in batch)
                self.refused = st
                return False
            self._answered(r)

    def _answered(self, r):
        """What the controller sent down with its acknowledgement: a cancel,
        and anything it wants typed INTO this job. The only downward channel
        a running job has is this reply, which is why `cancel` has always
        ridden it; a sign-in's code rides it the same way. One line, and only
        a job that opened a pty has anywhere to put it."""
        if r.get("cancel") and not self.canceled:
            self.cancel()
        if r.get("input") and self.tty is not None:
            with contextlib.suppress(OSError):
                os.write(self.tty, (str(r["input"]) + "\n").encode())

    # The job types whose whole run is one call into the agent, by the name
    # of the method: each is handed the job and its spec, and what it
    # answers is the job's state and exit. A type that does more than call
    # (compose, toolchain, the sign-ins) is spelled out in run(), and a type
    # in neither place is a command.
    RUNNERS = {
        "self-update": "self_update",
        "system": "system",
        # The node's own scanners over its projects (scan.py).
        "scan": "scan",
        "vm": "vm",
        "image": "image",
        "sign": "sign",
        "sign-key": "sign_key",
        "cache-clear": "cache_clear",
        "storage": "storage_measure",
        "avd-remove": "avd_remove",
        "phones-idle": "phones_idle",
        "tell": "tell",
    }

    def run(self):
        spec = self.job.get("spec") or {}
        error = ""
        # What this job is, before it is anything else: a job that fails
        # without having said a word leaves the row with an exit code and an
        # empty log, and there is nothing to look at but the number. Every
        # path below can now only ADD to this line.
        self.say(f"{self.job.get('type') or 'exec'}"
                 + (f": {spec['apply']}" if spec.get("apply") else "") + "\n")
        # Posted now: a job turns running at its first log post, and one
        # that works in this process (a disk measure, a cache clear) said
        # nothing more until its end, so its row read "assigned" all the
        # while it ran.
        self.flush()
        try:
            kind = self.job.get("type")
            runner = self.RUNNERS.get(kind) if isinstance(kind, str) else None
            if runner:
                state, code = getattr(self.agent, runner)(self, spec)
            elif kind == "compose":
                # Port 80 let go while containers start.
                with http80.paused():
                    state, code = self.agent.compose(self, spec)
            elif kind == "toolchain":
                # The census reads the store by running what is in it: not
                # while this job replaces or removes that.
                with store_changing():
                    state, code = self.agent.toolchain(self, spec)
                # A recipe landed or left: the session environment is built
                # from the store's layout when the session half is set up,
                # so a session opened after this would still not find the
                # new tool on PATH (lint-tools on a node, measured). The
                # loop makes it again; tmux sessions are untouched. A check
                # writes nothing, so nothing has moved.
                if spec.get("action") != "check":
                    # What an earlier release left of an agent whose pack
                    # the store now holds goes, so the store's is what runs.
                    self.agent.legacy_sweep()
                    self.agent.session_renew()
                    # What the store holds now, said before the end: the
                    # controller says which names landed from it, and read
                    # from the census of before the job, a toolchain that
                    # had just landed read as failed until the next hello
                    # (Build-Tools, installed, said failed). The store's
                    # part alone, the rest of the census following beside
                    # the loop; the whole census here where the controller
                    # takes no part of the store alone.
                    if not self.agent.store_said(spec.get("names")):
                        self.agent.hello()
            elif kind in ("agent-login", "agent-logout"):
                # A coding agent's sign-in and sign-out: one pair of jobs
                # for every agent, the spec naming which, and only one this
                # node's bundle carries with a sign-in its manifest
                # describes. A pty and the job's own channel; `aerie login`
                # drives its screens from the manifest's words
                # (scripts/lib/login-flow.py).
                which = str(spec.get("agent") or "") or unnamed_agent()
                if not re.fullmatch(r"[a-z][a-z0-9]{1,15}", which):
                    self.say("refused: a coding agent's sign-in names the agent it is for\n")
                    state, code = "failed", 64
                elif kind == "agent-login":
                    state, code = self.agent_login(spec, which)
                else:
                    state, code = self.agent_logout(spec, which)
                # Said on the next heartbeat rather than in five minutes:
                # the row that asked is waiting to read who signed in.
                self.agent._logins_at = 0
            elif kind in ("exec", "", None):
                state, code = self.exec(spec)
            else:
                # A kind of work this agent is from before: said, and
                # nothing run. It was taken for a command before, and a
                # spec that happened to carry one ran it.
                self.say(f"refused: this agent does not know a {kind} job, which a later one does: update this node's agent\n")
                state, code, error = "failed", 64, f"this agent does not know a {kind} job"
        except NotHeld as e:
            # Work in the account's folder this machine does not do as the
            # account (base.fs_holds): the row says that, and nothing ran as root.
            self.say(f"{e}\n")
            state, code, error = "failed", 70, str(e)
        except Exception as e:                       # noqa: BLE001 (reported, not raised)
            # Broad because a runner's bug is this job's failure, not the
            # agent's: the row carries the sentence, the journal the traceback.
            self.say(f"agent error: {type(e).__name__}: {e}\n")
            log(f"job {self.job.get('id')}: agent error: {type(e).__name__}: {e}\n"
                + traceback.format_exc().rstrip())
            state, code, error = "failed", 70, f"agent error: {type(e).__name__}"
        if self.canceled:
            state, error = "canceled", "stopped by the operator"
        elif state == "failed" and not error:
            # A handler that knows why says so (self_update: what held it).
            error = getattr(self, "why", "") or f"exit {code}"
        # A container came, went or moved: the session network's sets are
        # rebuilt from `docker ps` every ten seconds, and a session told by
        # its rebuild that the instance was up curled its port inside that
        # window and was refused, the pair not yet in the set. Read
        # again now, before the controller hears the job is done, so what
        # it reports up is reachable by the time anybody is told.
        if self.job.get("type") == "compose" \
                or os.path.basename(str((spec.get("argv") or [""])[0] or "")) == "docker":
            self.agent.sessnet.containers_at = 0.0
        self.report(state, code, error)
        self.agent.finished(self)
        if state == "succeeded" and self.job.get("type") == "self-update" and getattr(self, "installed", False):
            self.agent.reexec_when_idle()

    def report(self, state, code, error):
        """Post the job's end: its log first, then the result."""
        # Door 5: keep trying. The controller may be gone for a while; the
        # answer waits here, with backoff, until it is taken.
        #
        # ...but not for ever while the controller is there and will not take
        # it (a stuck job should time out, the more so
        # when the controller says it is complete). A log the controller
        # answers and refuses no longer holds the end back: the end is posted
        # anyway, and a controller that has the job as complete takes it as
        # already done. Past REPORT_GIVE_UP_S of answers that are refusals
        # the job is dropped with a line in the journal. A controller that
        # cannot be reached is waited for as before: that is door 5.
        self.reporting = True
        delay = 1
        refused_since = None
        while True:
            flushed = self.flush()
            st = 0
            if flushed or self.refused:
                st, _ = self.agent.ctl.call(
                    "result", {"job": self.job["id"], "state": state, "exit": code,
                               "error": error, "outputs": self.outputs},
                    timeout=20)
                if st == 200:
                    break
                # A 401 is the token, not the job: tried again once the
                # loop has mended it, and given up on with the refusals below.
                if st in (400, 403, 404):
                    log(f"{self.job['id']}: result refused ({st}); dropping it")
                    break
            if st or (not flushed and self.refused):
                refused_since = refused_since or time.time()
                if time.time() - refused_since > self.REPORT_GIVE_UP_S:
                    log(f"{self.job['id']}: the controller refused this job's end for "
                        f"{self.REPORT_GIVE_UP_S // 60} minutes (last {st or self.refused}); dropping it")
                    break
            else:
                refused_since = None
            self.refused = 0
            time.sleep(delay)
            delay = min(delay * 2, 60)

    def signin_env(self):
        """The environment an agent's sign-in or sign-out runs with: a
        job's own, whose PATH carries the toolchain store's programs, which
        is where a session finds an agent's; and ahead of it what an
        earlier release left pinned on this node, until the store holds
        that agent's pack (legacy.py), as a session's PATH has it."""
        env = dict(sdk_env(self.agent.state))
        older = legacy.path_dirs()
        if older:
            env["PATH"] = ":".join([*older, env["PATH"]])
        return env

    def report_env(self, env, spec):
        """What a sign-in reports with, put into its environment: the token
        the controller minted for it, the controller's address with the pin
        this node holds for it, and the node shape aerie's own checks look
        for. The pin with the address, always: without it the report checked
        the controller's certificate against the system's CAs, which a
        controller's own certificate never passes, so the sign-in was kept
        here and its row said reading the account until the next heartbeat
        that reads sign-ins said so, minutes later."""
        if spec.get("token"):
            env["AERIE_TOKEN"] = str(spec["token"])
        env.setdefault("AERIE_CONTROLLER", str(self.agent.state.get("controller") or ""))
        env.setdefault("AERIE_CONTROLLER_PIN", str(self.agent.state.get("pin") or ""))
        names.hand(env, "ROLE", "node", unless_set=True)
        env.setdefault("AERIE_NODE", str(self.agent.state.get("name") or ""))
        return env

    def store_bundle(self):
        """The controller's bundle fetched into the toolchain store as the
        job account, whose store it is; the directory it is in, or ''. A
        sign-in or a sign-out runs as the session account or as the
        account's own user, and fetching as that user gave it the store's
        own folder (WorkspaceMixin.bundle makes the store the fetcher's):
        the job account could then no longer write its store, the listing
        it reports its toolchains from looked elsewhere and found none, and
        the controller read the node as having no coding agent the moment
        a person signed in to one."""
        return self.agent.bundle(self, self.agent.drop_privileges({}))

    def login_bundle(self, agent, into, who, rooted):
        """The bundle a coding agent's sign-in runs from: the controller's,
        fetched now, since what an agent's manifest says of its sign-in is
        in the controller's bundle the moment its pack is added or updated
        and in the copy kept here only once something fetches it (a sign-in
        ran a flow from before its pack's update, met on a test install);
        `into`, the copy here, when the controller's cannot be had. ''
        with the refusal said when neither carries the agent's sign-in."""
        fresh = self.store_bundle()
        if fresh and rooted:
            fresh = os.path.realpath(os.path.join(ROOT_BUNDLE_DIR, "current"))
        for at in (fresh, into):
            if at and agent in agent_signins(at):
                return at
        self.say(f"refused: this node knows no coding agent called '{agent}' with a sign-in of its own\n")
        return ""

    def agent_login(self, spec, agent):
        """A coding agent's own sign-in on this machine, under a pty, as the
        SESSION account.

        A job of its own and not an exec, for two reasons that both matter.
        It drops to the session account rather than the enrolled job one:
        those are different accounts on purpose, and the credential has to
        land in the home a session will read it from, owned by the
        account that will read it. And it wants a PTY: the flow prints a URL
        and then a prompt with no newline after it, which down a pipe sits in
        a buffer nobody ever sees.

        The conversation is the job's own log going up and `input` on the
        reply to a log post coming down, the same channel `cancel` has used
        since the start. Nothing new is opened toward this machine.
        """
        who_name = self.agent.session_account()
        env = self.signin_env()
        names.hand(env, "NODE_ID", self.agent.state.get("node_id", ""))
        names.hand(env, "JOB", self.job["id"])
        if not who_name:
            self.say("refused: this node reports no session account, so there is "
                     "no home for a sign-in to land in\n")
            return "failed", 78
        # As the account's own user where its home is that user's,
        # from the root-owned bundle; as the session account otherwise.
        try:
            dropper = getattr(self.agent, "drop_for", None)
            if dropper:
                who, base, root_bb = dropper(env, str(spec.get("uid") or ""))
            else:
                who, base, root_bb = self.agent.as_user(env, who_name), env.get("HOME", ""), ""
        except RuntimeError as e:
            self.say(f"refused: {e}\n")
            return "failed", 78
        into = root_bb or self.store_bundle()
        if not into:
            return "failed", 69
        into = self.login_bundle(agent, into, who, bool(root_bb))
        if not into:
            return "failed", 64
        # The AerieOS account, so the bundle's own user_home resolves the
        # same per-account home bb-tty gives a session here. Resolved there
        # rather than here: one implementation of "where does this account
        # live on this machine", and it is that one.
        env["BUILDER_HOME"] = base or env.get("HOME", "")
        env["AERIE_ACCOUNT_UID"] = str(spec.get("uid") or "")
        # What the flow reports with, and where: the token the controller
        # minted for this sign-in, the controller's address, and the node
        # shape bb's own checks look for.
        self.report_env(env, spec)
        argv = ["bash", os.path.join(into, "scripts", "aerie"), "login", "--flow", "--agent", agent]
        # Where sign-ins are sealed, the folder its opened copy lives
        # in is there before the login writes through the home's link to it;
        # the token pass then seals what the login wrote.
        ready = getattr(self.agent, "token_login_ready", None)
        if ready:
            with contextlib.suppress(Exception):
                ready(str(spec.get("uid") or ""))
        master, slave = pty.openpty()
        self.say(f"signing in to {agent} on this machine; the URL follows\n")
        try:
            self.proc = subprocess.Popen(
                argv, stdin=slave, stdout=slave, stderr=slave,
                cwd="/tmp", env=names.mirror(env), start_new_session=True, close_fds=True, **who)
        except (OSError, ValueError) as e:
            os.close(master), os.close(slave)
            self.say(f"could not start the sign-in: {e}\n")
            return "failed", 70
        os.close(slave)
        self.tty = master
        deadline = time.monotonic() + int(spec.get("timeout") or 900)
        last_beat = time.time()
        try:
            while True:
                if time.monotonic() > deadline:
                    self.say("the sign-in was not finished in time\n")
                    self.cancel()
                    return "failed", 75
                try:
                    r, _, _ = select.select([master], [], [], 0.5)
                except (OSError, ValueError):
                    break
                if not r:
                    # Quiet: the flow is waiting at its prompt. A heartbeat
                    # post is how the code the person pasted gets here.
                    if time.time() - last_beat >= 1.0:
                        self.flush(keepalive=True)
                        last_beat = time.time()
                if r:
                    try:
                        chunk = os.read(master, 65536)
                    except OSError:
                        break
                    if not chunk:
                        break
                    said = chunk.decode("utf-8", "replace")
                    self.say(said)
                    # Posted now, not at the end: the controller reads the
                    # sign-in URL out of this log and hands the code back,
                    # and the flow does not end until it has the code. Held
                    # until the end, the card said "starting the sign-in"
                    # until the timeout, on every node (16 Sep).
                    self.flush()
                if self.proc.poll() is not None:
                    break
        finally:
            self.tty = None
            with contextlib.suppress(OSError):
                os.close(master)
        code = self.proc.wait()
        return ("succeeded" if code == 0 else "failed"), code

    def agent_logout(self, spec, agent):
        """A coding agent's own sign-out on this machine for one AerieOS account,
        as its own user or the SESSION account, in that account's home here: the other
        half of agent_login. The login is this machine's, so this machine
        is the one that lets go of it; the heartbeat that follows says so."""
        who_name = self.agent.session_account()
        env = self.signin_env()
        if not who_name:
            self.say("refused: this node reports no session account, so no sign-in lives here\n")
            return "failed", 78
        uid = str(spec.get("uid") or "")
        if not re.fullmatch(r"u_[0-9a-f]{8}", uid):
            self.say("refused: a sign-out names the account it is for\n")
            return "failed", 64
        # As the account's own user where its home is that user's,
        # from the root-owned bundle, as the sign-in is; the session account
        # otherwise.
        try:
            dropper = getattr(self.agent, "drop_for", None)
            if dropper:
                who, base, root_bb = dropper(env, uid)
            else:
                who, base, root_bb = self.agent.as_user(env, who_name), "", ""
        except RuntimeError as e:
            self.say(f"refused: {e}\n")
            return "failed", 78
        into = root_bb or self.store_bundle()
        if not into:
            return "failed", 69
        into = self.login_bundle(agent, into, who, bool(root_bb))
        if not into:
            return "failed", 64
        # The session account's home, which is this process's own where the
        # agent is not root and as_user changed nothing.
        env.setdefault("HOME", os.path.expanduser("~"))
        env["BUILDER_HOME"] = base or env["HOME"]
        env["AERIE_ACCOUNT_UID"] = uid
        names.hand(env, "ROLE", "node", unless_set=True)
        env.setdefault("AERIE_NODE", str(self.agent.state.get("name") or ""))
        self.say(f"signing out of {agent} on this machine\n")
        try:
            p = subprocess.run(["bash", os.path.join(into, "scripts", "aerie"), "login", "--out", "--agent", agent],
                               env=names.mirror(env), cwd="/tmp", capture_output=True, text=True,
                               timeout=int(spec.get("timeout") or 120), check=False, **who)
        except (OSError, subprocess.SubprocessError) as e:
            self.say(f"the sign-out did not run: {e}\n")
            return "failed", 70
        self.say((p.stdout or "") + (p.stderr or ""))
        # ...and its seal, where sign-ins are sealed: signed out is
        # nothing left here to open.
        forget = getattr(self.agent, "token_forget", None)
        if forget and p.returncode == 0:
            forget(uid, agent)
            # Said at once: the controller's list of what is sealed here
            # otherwise named this sign-in until the next hello.
            again = getattr(self.agent, "hello_again", None)
            if again:
                again(f"{uid} signed out of {agent}")
        return ("succeeded" if p.returncode == 0 else "failed"), p.returncode

    def exec(self, spec, own=False):
        """`own`: the argv is one of this agent's own programs (carry.py),
        said by the caller in this process and never by a job's spec, so
        the root agent runs it where it runs docker alone."""
        need = spec.get("requires") or []
        if isinstance(need, str):
            need = [need]
        held = set(self.agent.state.get("capabilities") or [])
        missing = [c for c in need if c not in held]
        if missing or "system" in need:
            # Door 7, in one line: the node refuses what it was not enrolled
            # to do, and says which capability was asked for. "system" is not
            # a capability an exec can ask for at all: root work is its own
            # job type, and only the configuration plane queues it.
            self.say(f"refused: this node is not enrolled for {', '.join(missing or need)}\n")
            return "failed", 77
        argv = [str(a) for a in (spec.get("argv") or [])]
        stores = self.agent.state.get("stores") or {}
        cwd = spec.get("cwd") or stores.get("data") or "/tmp"
        # The node's own toolchains, for EVERY job. A build is the case this
        # whole store exists for, and it was the one case that did not get
        # them (bug #45).
        env = dict(sdk_env(self.agent.state))
        names.hand(env, "NODE_ID", self.agent.state.get("node_id", ""))
        names.hand(env, "JOB", self.job["id"])
        # Docker work on the controller's own machine runs from the root
        # agent (docker_by_root), on the system's programs alone; on any
        # other node the mark means nothing and the job drops as ever.
        by_root = bool(spec.get("docker")) and self.agent.docker_by_root()
        # ...and docker alone, held here and not only by what the controller
        # queues: the mark turned any argv into root's on this machine, and
        # a job's env could point PATH at another docker.
        if by_root and ((argv[:1] != ["docker"] and not own) or spec.get("bb")):
            self.say("refused: a job run by the root agent here is docker itself, nothing else\n")
            return "failed", 77
        if by_root:
            env = root_docker_env()
            names.hand(env, "NODE_ID", self.agent.state.get("node_id", ""))
            names.hand(env, "JOB", self.job["id"])
        who = {} if by_root else self.agent.drop_privileges(env)
        bbv = [str(a) for a in (spec.get("bb") or [])]
        if bbv:
            # A bb verb, run from the bundle this controller ships with the
            # store as its SDK (docs/nodes.md phase 9): `aerie emu start` on a
            # node is this. In a directory of the project's under the data
            # store, so what the verb writes has somewhere to be collected from.
            into = self.agent.bundle(self, who)
            if not into:
                return "failed", 69
            argv = ["bash", os.path.join(into, "scripts", "aerie")] + bbv
            project = re.sub(r"[^A-Za-z0-9._-]", "_", str(spec.get("project") or "project"))
            cwd = os.path.join(stores.get("data") or "/tmp", "emu", project)
            self.agent.own_dir(cwd, who)
            env["AERIE_PROJECT"] = str(spec.get("project") or "")
        if not argv:
            self.say("refused: empty argv\n")
            return "failed", 64
        if not os.path.isdir(cwd):
            cwd = "/tmp"
        env.update(spec_env(spec, by_root))
        # Inputs: files from the project's dist/, fetched into the working
        # directory by name: an APK for the emulator to install.
        for f in (spec.get("files") or [])[:8]:
            name = os.path.basename(str(f))
            # Into this node's artifact store for the project, and used from
            # there: a second emulator run on the same build copies nothing,
            # and on a node across a slow link that is the difference the
            # store exists for. The size decides whether it is the same file:
            # the controller sends no digest for a dist/ path.
            keep = self.agent.artifact_dir(spec.get("project"), who)
            dest = os.path.join(keep or cwd, name)
            want = spec.get("sizes", {}).get(str(f)) if isinstance(spec.get("sizes"), dict) else None
            if keep and os.path.isfile(dest) and want and os.path.getsize(dest) == want:
                self.say(f"{f} is already on this node ({want} bytes)\n")
            else:
                # Into the job account's folder as that account, so the file
                # is its own and a link left at the name leads nowhere new.
                with fs_holds(who):
                    st, _ = self.agent.ctl.fetch(
                        f"file?job={self.job['id']}&path={urllib.parse.quote(str(f))}", dest)
                if st != 200:
                    self.say(f"could not fetch {f} from the controller ({st})\n")
                    return "failed", 69
                self.say(f"fetched {f} ({os.path.getsize(dest)} bytes)"
                         + (f" into {keep}" if keep else "") + "\n")
            if keep and os.path.dirname(dest) != cwd:
                link_input(cwd, name, dest, who)
        # A job with a source runs in a workspace of its own (docs/nodes.md
        # §6): the snapshot, materialized under the data store, with the
        # project's persistent cache beside it in the environment.
        src = self.job.get("source") or {}
        ws = None
        if src.get("digest"):
            ws = self.agent.materialize(self, src, who)
            if ws is None:
                return "failed", 66
            cwd = ws
            names.hand(env, "JOB_WORKSPACE", ws)
            project = re.sub(r"[^A-Za-z0-9._-]", "_", str(src.get("project") or spec.get("project") or "project"))
            cache = os.path.join(stores.get("cache") or "/tmp", project)
            self.agent.own_dir(cache, who)
            # Its last use, which the room keeper's prune by age reads
            # (cache_clear's older_days): a directory's own mtime moves only
            # when an entry is added, not when a build reads what is there.
            stamp_used(cache)
            names.hand(env, "CACHE", cache)
            names.hand(env, "JOB_PROJECT", project)
            self.say(f"workspace {ws} ({src.get('files', '?')} files); cache {cache}\n")
        try:
            timeout = float(spec.get("timeout") or 3600)
        except (TypeError, ValueError):
            timeout = 3600
        # Below the node's other work when the controller asks (a test run:
        # the emulator, a docker build and a session's own work keep the
        # CPU when they want it, and a run that only yields under contention
        # is not slower on a quiet box). The coreutils
        # nice in front of the command, not a fork hook: see preexec_fn
        # below on why this process must not run one.
        try:
            nice = int(spec.get("nice") or 0)
        except (TypeError, ValueError):
            nice = 0
        if 0 < nice <= 19 and shutil.which("nice"):
            argv = ["nice", "-n", str(nice)] + argv
        # ...and the kernel's to take before the sessions here.
        argv = oom_first(argv)
        try:
            p = subprocess.Popen(argv, cwd=cwd, env=names.mirror(env), stdout=subprocess.PIPE,
                                 stderr=subprocess.STDOUT, start_new_session=True,
                                 **who)
        except OSError as e:
            self.say(f"could not start {argv[0]}: {e}\n")
            return "failed", 126
        rc, killed, stopped = watched(self, p, timeout)
        if stopped:
            self.say("stopped\n")
            state, code = "canceled", 130
        elif killed:
            state, code = "failed", 124
        else:
            state, code = ("succeeded" if rc == 0 else "failed"), rc
        if ws is not None:
            self.agent.finish_workspace(self, ws, spec, state)
        elif state == "succeeded" and spec.get("outputs"):
            # No snapshot, but outputs asked for: what a bb verb wrote in
            # its directory comes back the same way a build's do.
            self.agent.deliver(self, cwd, spec.get("outputs") or [])
        return state, code

    @staticmethod
    def _kill(p, grace=60):
        # The whole session, not just the leader: a build spawns children
        # that would otherwise keep the pipe open and the job "running".
        # TERM first, then up to `grace` seconds for it to finish what it does
        # on TERM (a toolchain install removes its partial download, which
        # for flutter over NFS took longer than the two seconds this gave:
        # killed mid-delete, half of it stayed and read as installed),
        # then KILL whatever is left of the group.
        try:
            os.killpg(p.pid, 15)
        except OSError:
            return
        deadline = time.monotonic() + grace
        while time.monotonic() < deadline:
            if p.poll() is not None:
                break
            time.sleep(0.25)
        with contextlib.suppress(OSError):
            os.killpg(p.pid, 9)
