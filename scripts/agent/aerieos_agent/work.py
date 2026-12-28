"""The jobs that do a project's work: compose, toolchains, signing, images and system packages."""
import base64
import contextlib
import errno
import glob
import os
import re
import shutil
import stat
import subprocess
import sys
import time
import urllib.request
import zipfile
from . import carry, jobs, keyops, storage
from .base import DRIVER, OWN_COMPOSE, SANDBOX_BIN, SIGN_WORK, TOOLKIT, NotHeld, fs_holds, root_docker_env
from .stores import tc_root, tc_scope
from .backends import pkg_backend
from .toolchains import (held_recipes, pkg_name_ok, read_catalog, root_catalog, sdk_env, sysdeps_missing, sysdeps_refused, tc_dir,
                         tc_end_leftovers, tc_end_named, tc_place, tc_unfinished, tc_unplace, tc_users, tc_users_said, tc_verbs,
                         tc_wants_own)
from .gpu import DRIVER_PKG, _gpu_card


# More names than the catalog has recipes is a request that is wrong, not a
# batch to trim.
TC_NAMES_MAX = 64



def cache_age_days(path):
    """Days since a job last used a project's cache directory: its .used
    stamp, else the directory's own time; 0 for one that cannot be read,
    so a prune by age leaves it alone."""
    for p in (os.path.join(path, ".used"), path):
        with contextlib.suppress(OSError):
            return max(0.0, (time.time() - os.stat(p).st_mtime) / 86400)
    return 0.0

def _sign_work(kind, jid):
    """A signing job's folder under SIGN_WORK: on this machine's own
    memory, its parents root's and open to pass through alone."""
    root = os.path.join(SIGN_WORK, kind)
    os.makedirs(root, mode=0o711, exist_ok=True)
    for d in (SIGN_WORK, root):
        try:
            os.chmod(d, 0o711)
        except OSError:
            pass
    return os.path.join(root, re.sub(r"[^A-Za-z0-9_-]", "_", jid))


# The words the controller puts before a compose step's own command
# (devactions._stamped): `sh -c SCRIPT sh DIR NOTE CMD...`, the tree's commit
# and the time exported, and on a build the commit, the version and NOTE said.
STAMP_SAYS = "building commit"


def head_of(tree):
    """The commit a tree's HEAD names, read from its .git files alone (a
    worktree's pointer, a branch's file, packed-refs), or "": no program
    runs, so the root agent may read it in a tree a space's files are in."""
    g = os.path.join(tree, ".git")
    with contextlib.suppress(OSError, UnicodeError):
        if os.path.isfile(g):
            with open(g, encoding="utf-8") as f:
                line = f.read(4096).strip()
            if not line.startswith("gitdir: "):
                return ""
            g = os.path.join(tree, line[8:].strip())
        with open(os.path.join(g, "HEAD"), encoding="utf-8") as f:
            head = f.read(4096).strip()
        if re.fullmatch(r"[0-9a-f]{40,64}", head):
            return head
        if not head.startswith("ref: refs/"):
            return ""
        ref = head[5:].strip()
        if ".." in ref:
            return ""
        common = g
        with contextlib.suppress(OSError):
            with open(os.path.join(g, "commondir"), encoding="utf-8") as f:
                common = os.path.join(g, f.read(4096).strip())
        for base in (g, common):
            with contextlib.suppress(OSError):
                with open(os.path.join(base, ref), encoding="utf-8") as f:
                    v = f.read(128).strip()
                if re.fullmatch(r"[0-9a-f]{40,64}", v):
                    return v
        with open(os.path.join(common, "packed-refs"), encoding="utf-8") as f:
            for line in f:
                v, _, name = line.strip().partition(" ")
                if name == ref and re.fullmatch(r"[0-9a-f]{40,64}", v):
                    return v
    return ""


def runs_as(spec):
    """(uid, gid) an instance's env names its container to run as (PUID and
    PGID, as an app's Runs as writes them), or None: numbers alone, and
    never root's."""
    vals = {}
    for line in str((spec.get("files") or {}).get("instance.env") or "").splitlines():
        k, eq, v = line.partition("=")
        if eq and k.strip() in ("PUID", "PGID"):
            vals[k.strip()] = v.strip().strip("'\"")
    u = vals.get("PUID", "")
    g = vals.get("PGID", u)
    if not (u.isdigit() and g.isdigit()) or int(u) == 0 or int(g) == 0 or int(u) > 4294967294 or int(g) > 4294967294:
        return None
    return int(u), int(g)


def unstamped(argv, env):
    """A step run by the root agent, which runs docker and nothing else:
    the controller's stamp before it is done here instead (the commit read
    by head_of, the time, what a build says), and the docker command it
    wraps is what runs. (argv, env, words to say); argv unchanged where it
    is no stamp."""
    if len(argv) < 7 or argv[:2] != ["sh", "-c"] or argv[3] != "sh" or "exec \"$@\"" not in argv[2] \
            or "AERIE_BUILD_REV" not in argv[2]:
        return argv, env, ""
    rev = head_of(argv[4])
    env = {**env, "AERIE_BUILD_AT": time.strftime("%Y-%m-%dT%H:%MZ", time.gmtime())}
    if rev:
        env["AERIE_BUILD_REV"] = rev
    said = ""
    if STAMP_SAYS in argv[2]:
        said = (f"{STAMP_SAYS} {rev}\n" if rev else "") \
            + (f"stamped as version {env['AERIE_BUILD_VERSION']}\n" if env.get("AERIE_BUILD_VERSION") else "") \
            + (f"{argv[5]}\n" if argv[5] else "")
    return argv[6:], env, said


def led(path, machine=(0,), hops=64):
    """Where an absolute path really leads, and whether an account other
    than the machine's own made a link on the way: (real, made). What is
    not there is taken as named, as docker would make it; a loop of links
    leads nowhere, and is nobody's arrangement."""
    todo = [p for p in str(path).split("/") if p and p != "."]
    cur, made = "/", False
    while todo:
        name = todo.pop(0)
        if name == "..":
            cur = os.path.dirname(cur)
            continue
        nxt = cur.rstrip("/") + "/" + name
        try:
            s = os.lstat(nxt)
            target = os.readlink(nxt) if stat.S_ISLNK(s.st_mode) else None
        except OSError:
            cur = nxt
            continue
        if target is None:
            cur = nxt
            continue
        hops -= 1
        if hops < 0:
            return nxt, True
        if s.st_uid not in machine:
            made = True
        if target.startswith("/"):
            cur = "/"
        todo = [p for p in target.split("/") if p and p != "."] + todo
    return cur, made


LINK_LEADS = {"system": "the node's own system", "other": "files of another space",
              "store": "AerieOS's own store on this node"}


def links_led(watch, machine=(0,), stores=()):
    """The paths of a compose file that are links here, made by an account
    that is not the machine's own and leading into the node's system or
    another space's files: (refused, held), each a list of [path, where it
    leads, "system" or "other"], `held` the ones a person has acknowledged
    as they lead now.

    The controller judges a compose file's paths by their names and follows
    a link only where it has the path to look at. A session's link in its
    tree on this node never reaches it (a link out of the space is not
    synced), so ./data that is a link to / read there as the tree's own
    folder, and docker bound where it led. Followed here, where it is, by
    the controller's own tests, which the job carries: its system folders,
    the workspace and what of it is the space's own. `stores` are this
    node's own (its toolchains, caches, artifacts, the agent's files, its
    containers' data), which it knows best: a link into one is judged as
    one into its system is. A path named for what it is (/etc/localtime) is
    the controller's to list by its name, and a link only root made is the
    machine's own arrangement: neither is judged here."""
    if not isinstance(watch, dict):
        return [], []
    judged, named, ok = _places(watch, machine, stores)
    refused, held = [], []
    for p in (watch.get("paths") or [])[:256]:
        name = os.path.normpath(str(p))
        if not name.startswith("/") or judged(name):
            continue
        real, made = led(name, machine)
        real = named(real)
        kind = judged(real) if made and real != name else ""
        if kind:
            (held if ok.get(name) == real else refused).append([name, real, kind])
    return refused, held


def _places(watch, machine, stores):
    """What links_led judges a path by, of one job's `watch`: (a path's kind,
    "system", "store", "other" or "" for the space's own and for a share; a
    path under where the workspace really is, by the workspace's own name;
    what a person has acknowledged, path by path)."""
    ws = str(watch.get("workspace") or "")
    ws = os.path.normpath(ws) if ws.startswith("/") else ""
    ws_real = led(ws, machine)[0] if ws else ""
    system = [os.path.normpath(str(r)) for r in (watch.get("system") or []) if str(r).startswith("/")]
    marks = [str(m) for m in (watch.get("marks") or []) if m]
    own = [os.path.normpath(str(r)) for r in (watch.get("own") or []) if str(r).startswith("/")]
    kept = [os.path.normpath(str(r)) for r in stores if str(r).startswith("/")]
    ok = watch.get("ok") if isinstance(watch.get("ok"), dict) else {}

    def under(p, roots):
        return any(p == r or p.startswith(r + "/") for r in roots)

    def named(p):
        # Under where the workspace really is, said by the workspace's own
        # name: a node may keep it elsewhere, behind a link of its own.
        if ws and ws_real != ws and under(p, [ws_real]):
            return ws + p[len(ws_real):]
        return p

    def judged(p):
        # The space's own trees, and the instance's own data folder among
        # the node's stores, are its own wherever the node keeps them.
        if under(p, own):
            return ""
        if p == "/" or under(p, system) or any(m in p.split("/") for m in marks):
            return "system"
        if under(p, kept) or any(k.startswith(p + "/") for k in kept):
            return "store"
        if ws and (under(p, [ws]) or ws.startswith(p + "/")):
            return "other"
        return ""

    return judged, named, ok


def bind_place(d, watch, machine=(0,), stores=()):
    """Where the bind directory `d` really is as this is asked, or None where
    that is somewhere no person has acknowledged: what the folder is then
    made at, so a folder swapped for a link after links_led looked is judged
    again where it now leads."""
    judged, named, ok = _places(watch if isinstance(watch, dict) else {}, machine, stores)
    name = os.path.normpath(d)
    real, made = led(name, machine)
    if made and named(real) != name and not judged(name) and judged(named(real)) and ok.get(name) != named(real):
        return None
    return real


@contextlib.contextmanager
def bind_folder(real):
    """The folder `real` (a path with no link in it, bind_place's) made where
    it is missing, as (whether it was there, a descriptor on what holds it,
    its own name there). One part at a time and through no link at any of
    them: root makes and gives nothing where a link put there meanwhile
    leads. Raises OSError as os.makedirs does."""
    flags = os.O_PATH | os.O_DIRECTORY | os.O_NOFOLLOW | os.O_CLOEXEC
    had, name, holds, at = True, ".", None, os.open("/", flags)
    try:
        for name in [p for p in real.split("/") if p]:
            if holds is not None:
                os.close(holds)
            holds, at = at, None
            try:
                at = os.open(name, flags, dir_fd=holds)
            except FileNotFoundError:
                had = False
                os.mkdir(name, 0o777, dir_fd=holds)
                at = os.open(name, flags, dir_fd=holds)
            except NotADirectoryError:
                raise FileExistsError(errno.EEXIST, os.strerror(errno.EEXIST), real) from None
        yield had, (at if holds is None else holds), name
    finally:
        for fd in (holds, at):
            if fd is not None:
                os.close(fd)


class WorkMixin:
    """Agent's project-work jobs: one of the parts class Agent (agent.py) is made of."""

    # -- compose, locally (docs/nodes.md §7; roadmap #18) ----------------------
    def compose(self, job, spec):
        """One dev-instance action, run with the node's OWN docker.

        The controller still decides WHAT: it sends an ordered plan of argvs
        with the compose file and env beside them, and does the bookkeeping
        when this ends. What moved here is the execution, which is the whole
        point, because it is what let a node need an ssh key from the
        controller on top of the token it enrolled with. Nothing dials in
        now; docker is local.
        """
        if not shutil.which("docker"):
            job.say("refused: this node has no docker\n")
            return "failed", 78
        name = re.sub(r"[^A-Za-z0-9._-]", "_", str(spec.get("name") or "compose"))
        by_root = self.docker_by_root()
        cdir = os.path.join(OWN_COMPOSE if by_root else (self.state.get("stores") or {}).get("data") or "/tmp",
                            *([] if by_root else ["compose"]), name)
        who = self.drop_privileges({})
        if by_root:
            os.makedirs(os.path.dirname(cdir), mode=0o700, exist_ok=True)
            os.makedirs(cdir, mode=0o700, exist_ok=True)
            os.chmod(cdir, 0o700)
        else:
            self.own_dir(cdir, who)
        job.say(f"compose for {name} in {cdir}\n")
        # The compose file and the env, as the controller holds them: this
        # node never reads the project's tree for them, so a file edited on
        # the controller is the one that runs here.
        for fname, body in (spec.get("files") or {}).items():
            base = os.path.basename(str(fname))
            if not base or base.startswith("."):
                base = base or "file"
            path = os.path.join(cdir, base)
            # In the job account's folder, as that account; on the
            # controller's own machine the folder is root's and so is this.
            with fs_holds(None if by_root else who):
                with open(path, "w") as f:
                    f.write(str(body))
            job.say(f"wrote {base} ({len(str(body))} bytes)\n")
        # A path of the compose file that is a link out of the space, where
        # only this node can follow it (links_led): nothing is built or
        # started through one no person has acknowledged, and no folder is
        # made or handed on where it leads. Asked again before each step
        # that builds or starts, which is as near docker's own read of the
        # path as a check can be made.
        watch = spec.get("links") if isinstance(spec.get("links"), dict) else {}
        gated = {str(n) for n in (watch.get("before") or [])}
        mine = [str(v) for v in (self.state.get("stores") or {}).values()]
        refused, held = links_led(watch, stores=mine)
        if refused and any(isinstance(s, dict) and str(s.get("name") or "") in gated for s in (spec.get("plan") or [])[:8]):
            return self.link_refused(job, refused, held, 0)
        unled = {n for n, _real, _kind in refused}
        # The bind directories, made here rather than by a throwaway
        # container over ssh: this process is already on the machine that
        # has them, and docker creating a missing bind source as root is the
        # failure the whole mechanism exists to avoid.
        for d in (spec.get("dirs") or [])[:32]:
            d = str(d)
            if not d.startswith("/") or ".." in d.split("/"):
                job.say(f"skipping a bind directory that is not a plain path: {d}\n")
                continue
            if os.path.normpath(d) in unled:
                job.say(f"bind directory {d} is a link out of the space nobody has acknowledged: left as it is\n")
                continue
            # A socket or a device that is there (the daemon's socket) is
            # bound as it is: making it a directory can only fail, and that
            # ended every compose that mounted /var/run/docker.sock (diag
            # report #117). A plain file where a directory should be still
            # fails below, before the plan runs.
            with contextlib.suppress(OSError):
                mode = os.stat(d).st_mode
                if stat.S_ISSOCK(mode) or stat.S_ISCHR(mode) or stat.S_ISBLK(mode):
                    job.say(f"bind source {d} is a socket or a device, bound as it is\n")
                    continue
            try:
                # Only a directory this step makes is given to the session
                # account. One that was there already is somebody's: the
                # config directory of a container running as another user,
                # or a tree an administrator just chowned on request, and
                # handing it to the agent's account on every rebuild broke
                # the containers that owned it.
                place = bind_place(d, watch, stores=mine)
                if place is None:
                    job.say(f"bind directory {d} is a link out of the space nobody has acknowledged: left as it is\n")
                    continue
                with bind_folder(place) as (had, holds, last):
                    # ...to the account the container runs as, where its env
                    # names one (an app's Runs as) and this agent may give it:
                    # the job account's folder was one the app could not write.
                    runs = runs_as(spec) if os.geteuid() == 0 else None
                    give = lambda uid, gid: os.chown(last, uid, gid, dir_fd=holds, follow_symlinks=False)  # noqa: E731, B023
                    if not had and (runs or who):
                        with contextlib.suppress(OSError):
                            give(*(runs or (who["user"], who["group"])))
                    # One there already that this agent made for its job account
                    # before it knew whose it was (that account owns it) is
                    # handed on too, on the controller's own machine alone, where
                    # that account is AerieOS's own and owns no person's files;
                    # elsewhere it is a person's account, and their folder.
                    elif by_root and had and runs and who and (runs[0], runs[1]) != (who["user"], who["group"]):
                        with contextlib.suppress(OSError):
                            if os.stat(last, dir_fd=holds, follow_symlinks=False).st_uid == who["user"]:
                                give(*runs)
                                job.say(f"bind directory {d} given to {runs[0]}:{runs[1]}, the account the container runs as\n")
                job.say(f"bind directory {d}" + (" (already there, left as it is)" if had else "") + "\n")
            except OSError as e:
                # A bind source this machine cannot make. Whether that ends
                # the job depends on whether docker could do better: it runs
                # as root, so an agent that is root and failed has proved
                # docker will fail too, and a stale NFS handle or a file in
                # the way defeats any privilege. Then the up cannot work and
                # is not tried: docker would report the same mkdir in worse
                # words ("mkdir /devdata: file exists" over a stale handle,
                # measured 15 Sep). An unprivileged agent (a guest node)
                # names it and carries on, since docker may still make it.
                why = e.strerror or str(e)
                hopeless = (os.geteuid() == 0 or e.errno == errno.ESTALE
                            or isinstance(e, (NotADirectoryError, FileExistsError)))
                # A stale mount also answers "File exists" to the mkdir
                # while refusing to be read: asked once more, so the line
                # says which it is.
                stale = e.errno == errno.ESTALE or "stale" in why.lower()
                if not stale and isinstance(e, FileExistsError):
                    try:
                        os.stat(d)
                    except OSError as e2:
                        stale = e2.errno == errno.ESTALE
                hint = (": the mount under it is stale; remount it on this node" if stale
                        else ": something that is no folder is at that path" if isinstance(e, FileExistsError) else "")
                if not hopeless:
                    job.say(f"could not make {d}: {why}; this agent is not root, so docker may still\n")
                    continue
                job.say(f"could not make {d}: {why}{hint}\n")
                job.outputs.append({"kind": "compose", "steps_done": 0, "failed_at": "preparing"})
                return "failed", 73
        # What a container kept outside its own data folder, brought in before
        # anything builds or starts (carry.BRING): beside the plan and not a
        # step of it, since the controller counts those.
        bring = [str(a) for a in (spec.get("bring") or [])][:64]
        if bring and any(isinstance(s, dict) and s.get("name") == "starting" for s in (spec.get("plan") or [])[:8]):
            job.step("checking where its data is")
            as_root = by_root
            st_, code = job.exec({"argv": [sys.executable or "python3", "-c", carry.PROGRAMS["bring"], name, *bring], "cwd": cdir,
                                  "env": root_docker_env() if as_root else {k: v for k, v in os.environ.items() if k not in ("HOME", "USER", "LOGNAME")},
                                  "timeout": 7200, **({"docker": True} if as_root else {})}, own=True)
            if st_ != "succeeded":
                job.outputs.append({"kind": "compose", "steps_done": 0, "failed_at": "preparing"})
                return st_, code
        done = 0
        for stp in (spec.get("plan") or [])[:8]:
            if job.canceled:
                job.say("stopped\n")
                job.outputs.append({"kind": "compose", "steps_done": done})
                return "canceled", 130
            # An image shipped between two nodes: the build node
            # uploads what it saved to the controller, and the node the
            # instance lives on fetches it, so the project's source never
            # reaches a node that does not hold the project. The file is the
            # job's alone: named under its own compose directory, and removed
            # here once it has gone up.
            if stp.get("upload") or stp.get("fetch"):
                job.step(str(stp.get("name") or "shipping"))
                st_, code = self.ship_step(job, stp, cdir, None if by_root else who)
                if st_ != "succeeded":
                    job.outputs.append({"kind": "compose", "steps_done": done,
                                        "failed_at": stp.get("name")})
                    return st_, code
                done += 1
                continue
            # A container's data carried (carry.py): the step names one of
            # this agent's own programs and its arguments, and no program
            # comes with the job. So the root agent runs it too, where a
            # step's argv is docker and nothing else.
            own = str(stp.get("carry") or "")
            if own:
                if own not in carry.PROGRAMS:
                    job.say(f"refused: this agent carries no data by {own[:40]!r}\n")
                    job.outputs.append({"kind": "compose", "steps_done": done, "failed_at": stp.get("name")})
                    return "failed", 78
                args = [str(a).replace("{cdir}", cdir) for a in (stp.get("args") or [])][:16]
                argv = [sys.executable or "python3", "-c", carry.PROGRAMS[own], *args]
            else:
                argv = [str(a).replace("{cdir}", cdir) for a in (stp.get("argv") or [])]
            if not argv:
                continue
            if str(stp.get("name") or "") in gated:
                refused, held = links_led(watch, stores=mine)
                if refused:
                    return self.link_refused(job, refused, held, done)
            job.step(str(stp.get("name") or "working"))
            # The command, then its output: a log of output with no command
            # is unreadable, and the controller's own runner has always
            # written this line.
            job.say("$ " + (" ".join(["carry", own, *args]) if own else " ".join(argv)) + "\n")
            # The agent's OWN environment is the base here, unlike an exec
            # job: docker on this node should behave as it does for the
            # account that runs it, since a proxy, a DOCKER_CONFIG, a rootless
            # socket are all the node's own arrangement, and a compose that
            # ignored them would work by luck. Not who it is, though: the
            # job's drop gives HOME, USER and LOGNAME their account's, and
            # OpenRC hands a root service HOME=/root, which docker run as
            # another account cannot read and then finds no compose plugin.
            # A step that is no docker work (the checkout's git) stays the
            # job account's, in a folder that account may enter.
            as_root = by_root and not stp.get("as_job")
            env = root_docker_env() if as_root else {
                k: v for k, v in os.environ.items() if k not in ("HOME", "USER", "LOGNAME")}
            if not as_root:
                env.update(sdk_env(self.state))
            env.update({k: str(v).replace("{cdir}", cdir)
                        for k, v in (stp.get("env") or {}).items()})
            if as_root and not own:
                argv, env, said = unstamped(argv, env)
                if said:
                    job.say(said)
            what = {"argv": argv, "cwd": cdir if as_root or not by_root else "/tmp", "env": env,
                    "timeout": stp.get("timeout") or 1800, **({"docker": True} if as_root else {})}
            st_, code = job.exec(what, own=True) if own else job.exec(what)
            if st_ != "succeeded":
                job.outputs.append({"kind": "compose", "steps_done": done,
                                    "failed_at": stp.get("name")})
                return st_, code
            done += 1
        # The links it met and went through as acknowledged, or none: what
        # the controller's record of them is kept by.
        job.outputs.append({"kind": "compose", "steps_done": done,
                            **({"links": (refused + held)[:64]} if watch else {})})
        return "succeeded", 0

    def link_refused(self, job, refused, held, done):
        """A compose job stopped at a link out of the space nobody has
        acknowledged: each said in a line, and all of them sent with the
        result, which is how the controller comes to list one and ask."""
        for name, real, kind in refused:
            job.say(f"{name} is a link to {real} on this node ({LINK_LEADS.get(kind, kind)}), and nobody has acknowledged it\n")
        job.outputs.append({"kind": "compose", "steps_done": done, "failed_at": "links",
                            "links": (refused + held)[:64]})
        return "failed", 77

    def ship_step(self, job, stp, cdir, who=None):
        """One half of shipping an image: `upload` sends a file under
        this job's compose directory to the controller and removes it here;
        `fetch` brings one down into it. The path never leaves the compose
        directory, and the controller's verb is the only one either names.
        `who` is the account the directory is (nobody where it is root's
        own): the file is written as it."""
        path = str(stp.get("upload") or stp.get("dest") or "").replace("{cdir}", cdir)
        real = os.path.realpath(path)
        if not real.startswith(os.path.realpath(cdir) + "/"):
            job.say(f"refused: {path} is not in this job's directory\n")
            return "failed", 78
        verb = str(stp.get("to") or stp.get("fetch") or "")
        # The image a shipped instance runs, or the data a copied or
        # moved one carries (relocate.py on the controller).
        if not verb.startswith(("devimage", "devdata")):
            job.say(f"refused: not the controller's image or data verb: {verb[:40]}\n")
            return "failed", 78
        what = "the data" if verb.startswith("devdata") else "the image"
        if stp.get("upload"):
            # Opened as the account the folder is, and never through a link
            # at its name: that account can put one there after any check,
            # and root would send what it leads to. What is sent is the
            # file that was opened, whatever the name holds afterwards.
            try:
                with fs_holds(who):
                    fd = os.open(real, os.O_RDONLY | os.O_NOFOLLOW | os.O_NONBLOCK)
            except NotHeld:
                raise
            except OSError:
                job.say(f"nothing to send: {path} is not there\n")
                return "failed", 66
            st = os.fstat(fd)
            if not stat.S_ISREG(st.st_mode):
                os.close(fd)
                job.say(f"nothing to send: {path} is not a file\n")
                return "failed", 66
            with os.fdopen(fd, "rb") as f:
                job.say(f"sending {what} to the controller ({st.st_size >> 20} MB)\n")
                if self.state.get("reach") == "public" and verb.startswith("devdata"):
                    # A tunnel's edge may cap a request's body (Cloudflare: 100
                    # MB): in pieces.
                    code, r = self.ctl.upload_pieces(verb, f, 64 << 20, timeout=int(stp.get("timeout") or 3600),
                                                     say=lambda off: job.say(f"  {off >> 20} MB sent\n"))
                else:
                    code, r = self.ctl.upload(verb, f, timeout=int(stp.get("timeout") or 3600))
            with contextlib.suppress(OSError), fs_holds(who):
                os.remove(real)
            if code != 200:
                job.say(f"the controller answered {code}: {(r or {}).get('error') or ''}\n")
                return "failed", 75
            job.say("sent, and removed here\n")
            return "succeeded", 0
        job.say(f"fetching {what} from the controller\n")
        with fs_holds(who):
            code, _ = self.ctl.fetch(verb, real, timeout=int(stp.get("timeout") or 3600))
        if code != 200:
            job.say(f"the controller answered {code}\n")
            return "failed", 75
        job.say(f"fetched ({os.path.getsize(real) >> 20} MB)\n")
        return "succeeded", 0

    def cache_clear(self, job, spec):
        """Drop this node's build caches: one project's, or all of them.
        The one thing that goes wrong with caches is a full disk, and this
        is the button for it (docs/nodes.md §6). With older_days, only the
        ones no job has used for that long (the controller's room keeper),
        read off the stamp a job leaves (.used), else the
        directory's own time."""
        root = (self.state.get("stores") or {}).get("cache") or ""
        if not root or not os.path.isdir(root):
            job.say("no cache store here\n")
            return "succeeded", 0
        project = str(spec.get("project") or "")
        # A project's name, never "." or "..": the old clean-up kept dots, so
        # ".." named the store's parent and root removed it whole.
        if project and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,99}", project):
            job.say(f"refused: {project!r} is not a space's name\n")
            return "failed", 64
        targets = [os.path.join(root, project)] if project else \
                  [os.path.join(root, d) for d in os.listdir(root)]
        try:
            days = float(spec.get("older_days") or 0)
        except (TypeError, ValueError):
            days = 0
        n = 0
        real_root = os.path.realpath(root)
        for t in targets:
            if days > 0 and cache_age_days(t) < days:
                continue
            # Only a folder itself directly in the store, never a link out
            # of it.
            if os.path.islink(t) or os.path.dirname(os.path.realpath(t)) != real_root:
                job.say(f"skipped {t}: not a folder of the cache store's own\n")
                continue
            if os.path.isdir(t):
                shutil.rmtree(t, ignore_errors=True)
                job.say(f"removed {t}\n")
                n += 1
        job.say(f"cleared {n} director{'y' if n == 1 else 'ies'}\n")
        self.hello()
        return "succeeded", 0

    def phones_idle(self, job, spec):
        """The room keeper's: every project's phones here that are not
        running and have not started for `older_days` give back their
        quick-boot snapshot. A phone and its data are never removed here;
        its next start boots cold. Then a walk, so the page shows it."""
        try:
            days = max(1.0, float(spec.get("older_days") or 7))
        except (TypeError, ValueError):
            days = 7.0
        now, freed, n = time.time(), 0, 0
        for _uid, d in storage.avd_homes(storage.SESSION.get("home") or ""):
            # As the home's owner: the folder is theirs, and a link they left
            # at snapshots had root remove whatever it led to.
            with fs_holds(storage.home_owner(os.path.dirname(os.path.dirname(d)))):
                for proj in sorted(os.listdir(d))[:300]:
                    pd = os.path.join(d, proj)
                    if not storage.NAME_RE.match(proj) or not os.path.isdir(pd):
                        continue
                    for x in sorted(os.listdir(pd)):
                        avd = os.path.join(pd, x)
                        snaps = os.path.join(avd, "snapshots")
                        if not x.endswith(".avd") or not os.path.isdir(snaps) or storage.avd_running(avd):
                            continue
                        ran = next((os.path.getmtime(os.path.join(avd, f)) for f in ("hardware-qemu.ini", "emulator-user.ini")
                                    if os.path.exists(os.path.join(avd, f))), os.path.getmtime(avd))
                        if (now - ran) / 86400 < days or not os.listdir(snaps):
                            continue
                        mb = (storage._du_children(snaps) or {}).get("", 0)
                        for s in os.listdir(snaps):
                            shutil.rmtree(os.path.join(snaps, s), ignore_errors=True)
                        freed += mb or 0
                        n += 1
                        job.say(f"{proj}'s {x[:-4]}: quick-boot snapshot removed, {mb} MB (not started for "
                                f"{int((now - ran) / 86400)} days)\n")
        job.say(f"{n} snapshot{'' if n == 1 else 's'} removed, {freed} MB freed\n")
        if n:
            storage.measure(self.state)
            self.hello()
        return "succeeded", 0

    def avd_remove(self, job, spec):
        """A project's phone off this node: one account's AVD, its
        .avd folder and its .ini, which aerie emu start makes again. Refused
        while the emulator holds it; every name checked against the shape
        aerie emu gives it, and the folder found only under the homes'
        avd-projects, so a spec names nothing else."""
        project, uid, name = (str(spec.get(k) or "") for k in ("project", "uid", "name"))
        if not storage.NAME_RE.match(project) or not storage.AVD_RE.match(name) \
                or (uid and not storage.UID_RE.match(uid)):
            job.say("not a phone's name\n")
            return "failed", 2
        d = dict(storage.avd_homes(storage.SESSION.get("home") or "")).get(uid)
        avd = os.path.join(d, project, name + ".avd") if d else ""
        if not avd or not os.path.isdir(avd):
            job.say(f"{name} is not one of {project}'s phones on this node\n")
            return "failed", 2
        if storage.avd_running(avd):
            job.say(f"{name} is running: stop it (aerie emu stop in the space's session) and remove it then\n")
            return "failed", 75
        with fs_holds(storage.home_owner(os.path.dirname(os.path.dirname(d)))):
            shutil.rmtree(avd, ignore_errors=True)
            with contextlib.suppress(OSError):
                os.remove(os.path.join(d, project, name + ".ini"))
        if os.path.isdir(avd):
            job.say(f"could not remove all of {avd}\n")
            return "failed", 1
        job.say(f"removed {name}, {project}'s phone: its next aerie emu start makes it again\n")
        job.say("measuring the disks again for the Storage page\n")
        storage.measure(self.state)
        self.hello()
        return "succeeded", 0

    def storage_measure(self, job, spec):
        """The Storage page's Measure now: a walk of the disks at once
        rather than at the next hour, then a hello so the tab has it."""
        job.say("measuring the disks\n")
        got = storage.measure(self.state)
        job.say(f"measured {len(got.get('filesystems') or [])} filesystems and "
                f"{len(got.get('projects') or {})} spaces in {got.get('took_s', 0)}s\n")
        self.hello()
        return "succeeded", 0

    # -- toolchains (docs/nodes.md §6) --------------------------------------------
    def toolchain(self, job, spec):
        """`aerie toolchains install|remove NAME` against this node's toolchain store,
        with the bb the controller ships: the bundle (bb, its library, the
        catalog) is fetched by digest into the store and run from there as
        the enrolled account, SDK_ROOT pointing at the store. One catalog,
        per-node state; the census reports what landed."""
        store = tc_root(self.state)
        if not store:
            job.say("refused: this node has no toolchain store\n")
            return "failed", 78
        action = spec.get("action")
        names = [re.sub(r"[^A-Za-z0-9:;._-]", "", str(n)) for n in (spec.get("names") or [])]
        # Every name it was sent, or a refusal that says so: this kept the
        # first eight and dropped the rest without a word, so a batch of
        # nine reported success with the ninth never tried, and the move of
        # twenty-eight installed eight.
        if len(names) > TC_NAMES_MAX:
            job.say(f"refused: {len(names)} toolchains in one job; at most {TC_NAMES_MAX}\n")
            return "failed", 64
        # clean among them: the controller queued it and this line refused it
        # before its branch below, so taking a retired node's directory off
        # a store always failed (the audit of 13 Nov).
        if action not in ("install", "remove", "sysdeps", "check", "clean") or (
                not names and action not in ("sysdeps", "check")):
            job.say("refused: a toolchain job installs or removes named toolchains, "
                    "installs the system packages the held ones need, checks "
                    "what is newer upstream, or takes a retired node's directory off the store\n")
            return "failed", 64
        who = self.drop_privileges({})
        into = self.bundle(job, who)
        if not into:
            return "failed", 69
        if action == "sysdeps":
            return self.sysdeps(job, names, into)
        # What cuts the network for a declared pack's steps where the job
        # account cannot, from the bundle just fetched.
        if action == "install":
            self.refresh_netcut_tool()
        # The NVIDIA driver, a member of the batch like any row, but
        # the machine's and not the store's: installed or removed as root by
        # bb-sandbox, after the store's names, since it ends at a restart.
        drv = [n for n in names if n == DRIVER or n.startswith(DRIVER + ":")]
        # ...and the container toolkit beside it, the machine's as well.
        ctk = [n for n in names if n == TOOLKIT]
        names = [n for n in names if n not in drv and n not in ctk]
        if action == "clean":
            # A retired node's directory on the store. The controller
            # offered these names; each is checked again here: a node id at
            # the top of the store, never this node's own, and nothing
            # running from it.
            base = (self.state.get("stores") or {}).get("toolchains") or ""
            bad = 0
            for name in names:
                job.step(name)
                d = os.path.join(base, name)
                if (not base or name == tc_scope() or not re.fullmatch(r"n_[0-9a-f]{4,32}", name)
                        or not os.path.isdir(d)):
                    job.say(f"refused: {name} is not a directory this node may take off the store\n")
                    bad += 1
                    continue
                users = tc_users(d)
                if users:
                    job.say(tc_users_said(name, users))
                    bad += 1
                    continue
                job.say(f"== taking {d} off the store\n")
                try:
                    shutil.rmtree(d)
                except OSError as e:
                    job.say(f"could not take {d} off: {e}\n")
                    bad += 1
            self.hello()
            return ("failed", 1) if bad else ("succeeded", 0)
        if action == "check":
            # apt's lists brought current, as root, so the census after the
            # check says what the driver would update to: beside the rows'
            # own asking, since neither waits on the other and the lists
            # alone take half a minute.
            lists = None
            if _gpu_card() and os.access(SANDBOX_BIN, os.X_OK):
                self.refresh_sandbox_tool(job)
                # A process of its own, its words kept for the log's end: the
                # job holds one watched process at a time, the rows' check.
                with contextlib.suppress(OSError):
                    lists = subprocess.Popen([SANDBOX_BIN, "gpu-driver", "refresh"], stdin=subprocess.DEVNULL,
                                             stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                                             errors="replace", start_new_session=True)
            # What is newer upstream, asked from HERE rather than from the
            # controller, because the answer is about this store: the version
            # a recipe would fetch is the same everywhere, but what is
            # installed to compare it against is the node's. One command for
            # every name, because `aerie toolchains check` with no argument
            # already means all of them, and the controller reads the TSV out
            # of this job's log.
            job.step("checking")
            job.say(f"== aerie toolchains check {' '.join(names)}\n")
            ended = job.exec({"argv": ["bash", os.path.join(into, "scripts", "aerie"),
                                        "toolchains", "check", *names],
                               "cwd": store, "timeout": spec.get("timeout") or 900,
                               "env": sdk_env(self.state)})
            if lists is not None:
                said = ""
                try:
                    if getattr(job, "canceled", False):
                        raise subprocess.TimeoutExpired(lists.args, 0)
                    said = lists.communicate(timeout=300)[0] or ""
                except subprocess.TimeoutExpired:
                    jobs.Job._kill(lists)
                    lists.wait()
                job.say("$ " + " ".join(lists.args) + "\n" + said)
                self.hello_again("the GPU driver check refreshed apt")
            return ended
        bad = 0
        # The catalog the bundle carries, for where each toolchain lives:
        # what an update or a removal would pull out from under whatever is
        # running it.
        try:
            cat = read_catalog(into)
            cat = cat.get("toolchains", cat) if isinstance(cat, dict) else cat
            cat = {e.get("name"): e for e in (cat if isinstance(cat, list) else cat.values())
                   if isinstance(e, dict)}
        except (AttributeError, TypeError):
            cat = {}
        ending = [p for p in (spec.get("end") or []) if isinstance(p, int) and not isinstance(p, bool) and p > 1][:16] \
            if action in ("install", "remove") and isinstance(spec.get("end"), list) else []
        for name in names:
            # Which one it is on, for the tab's "Installing …". Only compose
            # jobs set this before, so a toolchain job on a node drew the verb
            # with nothing after it.
            job.step(name)
            # Refused while anything is running from it: a session's build,
            # its emulator, a Gradle daemon. Named, so the operator knows whose.
            d = tc_dir(store, name, cat.get(name), action)
            users = tc_users(d) if d else []
            # An install over one that did not finish: what still runs from
            # that folder is the failed install's own (its first run, a
            # version probe that never came back), ended here where the
            # agent is root, since nobody else will.
            unfinished = action == "install" and tc_unfinished(store, name, cat.get(name))
            if users and unfinished:
                users = tc_end_leftovers(d, users, job.say)
            # ...and what a person read on the refusal before this one and
            # chose to end (the page's End these and update): those pids,
            # where they still use the folder.
            if users and ending:
                users = tc_end_named(d, users, ending, job.say)
            if users:
                said = tc_users_said(name, users)
                job.say(said)
                # ...and the refusal's one sentence is why the job failed,
                # where the Jobs page says it: it read "exit 1".
                job.why = said.strip().splitlines()[-1].partition("refused: ")[2]
                bad += 1
                continue
            if action == "install" and not self._system_deps(job, name, into):
                bad += 1
                continue
            # One verb, or a remove and then the install for a recipe that
            # cannot update in place (tc_verbs): the remove that fails
            # ends this name there, with the old one still installed.
            # ...and it is an install, whatever the half-made folder would
            # have had tc_verbs choose: the installer clears what was left.
            verbs = ["install"] if unfinished else tc_verbs(store, name, cat.get(name), action)
            # A toolchain that cannot run from a share (its entry's
            # local_disk), where this store is one, is kept on the node's
            # own disk and mounted at its place: made before a first
            # install, after the verbs are chosen, since its empty folder
            # is no install to update.
            placed = (verbs == ["install"] and tc_wants_own(store, name, cat.get(name))
                      and tc_place(store, name, cat.get(name), who, job.say))
            for verb in verbs:
                job.say(f"== aerie toolchains {verb} {name}\n")
                st_, code = job.exec({"argv": ["bash", os.path.join(into, "scripts", "aerie"),
                                                "toolchains", verb, name],
                                       "cwd": store, "timeout": spec.get("step_timeout") or spec.get("timeout") or 3600,
                                       "env": sdk_env(self.state)})
                if st_ != "succeeded":
                    bad += 1
                    # ...and taken away again with an install that did not
                    # land, which leaves it empty.
                    if placed:
                        tc_unplace(store, name, who, job.say)
                    if st_ == "canceled":
                        return st_, code
                    break
            else:
                # A removal takes what was kept on the node's own disk too.
                if action == "remove":
                    tc_unplace(store, name, who, job.say)
                # Landed: the terminal server is started again now, not when
                # the whole batch ends, so a session opened meanwhile has it
                # on its PATH (one opened an hour into
                # a batch still had the old environment). Open sessions run on.
                if action == "install":
                    self.session_renew()
        # The machine's own two, in the order each needs: the toolkit hands
        # the driver's libraries to a container, so it goes on after the
        # driver and comes off before it.
        own = [*drv[:1], *ctk[:1]] if action == "install" else [*ctk[:1], *drv[:1]]
        for name in own:
            mine = TOOLKIT if name == TOOLKIT else DRIVER
            job.step(mine)
            pkg = name.partition(":")[2] if mine == DRIVER else ""
            if pkg and not DRIVER_PKG.fullmatch(pkg):
                job.say(f"refused: {pkg} is not a driver package apt offers by that name\n")
                bad += 1
            elif not os.access(SANDBOX_BIN, os.X_OK):
                # The stamp, as every job that changes the machine itself
                # asks; bb-sandbox refuses by itself where it is not root.
                job.say(f"refused: {mine} is this machine's own, and this node was not "
                        f"provisioned as an AerieOS sandbox ({SANDBOX_BIN} is not here)\n")
                bad += 1
            else:
                self.refresh_sandbox_tool(job)
                verb = "gpu-container" if mine == TOOLKIT else "gpu-driver"
                job.say(f"== bb-sandbox {verb} {action} {pkg}\n")
                if self._sh(job, [SANDBOX_BIN, verb, action, *([pkg] if pkg else [])], timeout=2400):
                    bad += 1
        # The machine's own two are the whole census's to read (the driver,
        # the card, what a container is given); what the store holds is said
        # by the job's end (jobs.py), read after this job has let go of it.
        if own:
            self.hello()
        if bad:
            job.say(f"{bad} of {len(names) + len(own)} did not {action}\n")
            return "failed", 1
        return "succeeded", 0

    def sign(self, job, spec):
        """Sign one build from the project's dist/ with one of its keys:
        the build fetched as a job input, the key fetched over this
        agent's channel for this job alone, both into a 0700 directory of the
        enrolled account that is removed whatever happens. zipalign then
        apksigner for an .apk, jarsigner for an .aab, verified, and the result
        delivered to dist/ as NAME-signed. The passwords reach the tools in
        their environment, which another account cannot read.

        Refused where a session could read the key while it is used: an agent
        that is not root runs its jobs as the account its sessions run as,
        and so does one whose enrolled account is the session one."""
        enrolled = str(self.state.get("user") or "")
        if os.geteuid() != 0 or not enrolled or enrolled == "root" or enrolled == self.session_account():
            job.say("refused: jobs and Claude sessions run as one account on this node, so a session "
                    "could read the key while it is used; sign on a node provisioned as a sandbox\n")
            return "failed", 77
        route, rel = str(spec.get("route") or ""), str(spec.get("file") or "")
        kind = os.path.splitext(rel)[1].lower()
        if kind not in (".apk", ".aab") or not route:
            job.say("refused: a sign job names a route and an .apk or .aab\n")
            return "failed", 64
        store = tc_root(self.state)
        tools = {}
        if kind == ".apk":
            bt = sorted(glob.glob(os.path.join(store, "android", "build-tools", "*")),
                        key=lambda d: [int(x) if x.isdigit() else 0
                                       for x in re.split(r"[.-]", os.path.basename(d))])
            for name in ("zipalign", "apksigner", "aapt2"):
                hit = next((os.path.join(d, name) for d in reversed(bt)
                            if os.access(os.path.join(d, name), os.X_OK)), "")
                if not hit:
                    job.say(f"no {name} on this node: install android-tools from the Library\n")
                    return "failed", 69
                tools[name] = hit
        else:
            tools["jarsigner"] = os.path.join(store, "jdk", "bin", "jarsigner")
            if not os.access(tools["jarsigner"], os.X_OK):
                job.say("no jarsigner on this node: install the jdk from the Library\n")
                return "failed", 69
        env = dict(sdk_env(self.state))
        who = self.drop_privileges(env)
        work = _sign_work("build", job.job["id"])
        try:
            os.makedirs(work, mode=0o700, exist_ok=True)
            os.chmod(work, 0o700)
            # Fetched while the folder is root's alone, and the folder given
            # to the account only then: from there on a name in it is the
            # account's to point elsewhere, and root writes nothing by name.
            src = os.path.join(work, "in" + kind)
            st, _ = self.ctl.fetch(f"file?job={job.job['id']}&path={urllib.parse.quote(rel)}", src)
            if st != 200:
                job.say(f"could not fetch {rel} from the controller ({st})\n")
                return "failed", 69
            if who:
                os.chown(src, who["user"], who["group"])
                os.chown(work, who["user"], who["group"])
            # Which app it is, so the controller can hand the key its package
            # is mapped to: aapt2 for an .apk; a bundle's
            # manifest is a protobuf no tool here reads, and the package name
            # is the one string in it shaped like one after "package".
            package = ""
            if kind == ".apk":
                with contextlib.suppress(OSError, subprocess.SubprocessError):
                    # The store's aapt2, as the account the store is.
                    p = subprocess.run([tools["aapt2"], "dump", "packagename", src], capture_output=True,
                                       text=True, timeout=60, check=False, env=env, cwd=work, **who)
                    package = (p.stdout or "").strip().splitlines()[0] if p.returncode == 0 and p.stdout.strip() else ""
            else:
                with contextlib.suppress(OSError, KeyError, zipfile.BadZipFile):
                    with zipfile.ZipFile(src) as z:
                        man = z.read("base/manifest/AndroidManifest.xml")
                    at = man.find(b"package")
                    got = re.search(rb"[A-Za-z][A-Za-z0-9_]*(?:\.[A-Za-z][A-Za-z0-9_]*)+", man[at:at + 400]) if at >= 0 else None
                    package = got.group(0).decode() if got else ""
            if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_]*(\.[A-Za-z][A-Za-z0-9_]*)+", package or ""):
                package = ""
            if package:
                job.say(f"the build is {package}\n")
            st, k = self.ctl.call("signing-key", {"job": job.job["id"], "package": package}, timeout=30)
            if st != 200 or not isinstance(k, dict) or not k.get("keystore"):
                job.say(f"the controller did not hand over the key: {(k or {}).get('error') or st}\n")
                return "failed", 69
            ks = keyops.private(work, "key", base64.b64decode(k["keystore"]), who)
            env.update({"AERIE_KS_PASS": str(k.get("store_pass") or ""),
                        "AERIE_KEY_PASS": str(k.get("key_pass") or k.get("store_pass") or "")})
            # A rotated key: the key it replaced signs first and
            # the proof says the new one takes over, from Android 9 on.
            prev = k.get("previous") if kind == ".apk" and k.get("lineage") else None
            if prev:
                pks = keyops.private(work, "previous", base64.b64decode(prev.get("keystore") or ""), who)
                lin = keyops.private(work, "lineage", base64.b64decode(k.get("lineage") or ""), who)
                env.update({"AERIE_PREV_KS": str(prev.get("store_pass") or ""),
                            "AERIE_PREV_KEY": str(prev.get("key_pass") or prev.get("store_pass") or "")})
            elif k.get("previous"):
                job.say("a bundle carries no proof of rotation: it is signed with the new key alone, "
                        "and Play upgrades its own key\n")
            alias = str(k.get("alias") or "")
            out = os.path.join(work, "out" + kind)

            def step(argv, what):
                try:
                    p = subprocess.run(argv, env=env, cwd=work, capture_output=True, text=True,
                                       timeout=600, check=False, **who)
                except (OSError, subprocess.SubprocessError) as e:
                    job.say(f"{what} did not run: {e}\n")
                    return None
                said = ((p.stdout or "") + (p.stderr or "")).strip()
                if p.returncode != 0:
                    job.say(f"{what} failed (exit {p.returncode}): {said[-800:]}\n")
                    return None
                return said
            if kind == ".apk":
                aligned = os.path.join(work, "aligned.apk")
                if step([tools["zipalign"], "-p", "-f", "4", src, aligned], "zipalign") is None:
                    return "failed", 1
                first = (["--ks", pks, "--ks-key-alias", str(prev.get("alias") or ""),
                          "--ks-pass", "env:AERIE_PREV_KS", "--key-pass", "env:AERIE_PREV_KEY", "--next-signer"]
                         if prev else [])
                tail = (["--lineage", lin, "--rotation-min-sdk-version", "28"] if prev else [])
                if step([tools["apksigner"], "sign", *first, "--ks", ks, "--ks-key-alias", alias,
                         "--ks-pass", "env:AERIE_KS_PASS", "--key-pass", "env:AERIE_KEY_PASS",
                         *tail, "--out", out, aligned], "apksigner sign") is None:
                    return "failed", 1
                said = step([tools["apksigner"], "verify", "--verbose", "--print-certs", out], "apksigner verify")
            else:
                if step(["cp", "--", src, out], "the copy to sign") is None:
                    return "failed", 1
                if step([tools["jarsigner"], "-keystore", ks, "-storepass:env", "AERIE_KS_PASS",
                         "-keypass:env", "AERIE_KEY_PASS", out, alias], "jarsigner") is None:
                    return "failed", 1
                said = step([tools["jarsigner"], "-verify", out], "jarsigner -verify")
            if said is None:
                return "failed", 1
            got = re.search(r"SHA-256 digest:\s*([0-9a-fA-F]{64})", said)
            cert = got.group(1).upper() if got else ""
            # Which signature schemes verified, as apksigner says it; a
            # bundle is a jar signature (the row says so).
            schemes = ",".join(re.findall(r"Verified using (v\d(?:\.\d)?) scheme[^:]*:\s*true", said)) \
                if kind == ".apk" else "jar"
            want = str(k.get("sha256") or "").replace(":", "").upper()
            if cert and want and cert != want:
                job.say("the signed build carries another certificate than the key that was kept\n")
                return "failed", 1
            base = os.path.basename(rel)[:-len(kind)]
            base = base.replace("-unsigned", "") if "-unsigned" in base else base
            name = f"{base}-signed{kind}"
            # Read as the account that signed it (as deliver() reads a job's
            # outputs): the folder is that account's.
            with fs_holds(who):
                st, r = self.ctl.upload(f"artifact?job={job.job['id']}&name={name}&signed={route}"
                                        f"&cert={cert or want}&schemes={schemes}&key={k.get('key') or 'default'}"
                                        + (f"&rotated={prev.get('key')}" if prev else ""), out)
            if st != 200 or r.get("error"):
                job.say(f"could not deliver {name}: {r.get('error') or st}\n")
                return "failed", 1
            job.say(f"signed {rel} for {route} with the {k.get('key') or 'default'} key, {alias} "
                    f"({str(k.get('sha256') or '')[:23]}…): {r['path']}\n")
            job.outputs.append({"kind": "artifact", "path": r["path"], "size": r.get("size"),
                                "sha256": r.get("sha256"), "signed": route,
                                "cert": k.get("sha256") or ""})
            return "succeeded", 0
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def sign_key(self, job, spec):
        """The controller's signing key work, on this node
        (the controller runs nothing): a keystore checked, a
        key made, a key wrapped under a backup's password, a rotation's
        proof, or a release's APK signed (keyops.py). What the job needs
        comes over this agent's channel for it alone (signing-key) and what
        it made goes back the same way (signing-result, and signing-put for
        a signed APK); none of it is written but into a 0700 directory of the
        enrolled account, removed whatever happens. Refused where a session
        could read it, as a sign job is."""
        jid = job.job["id"]

        def answer(r):
            st, got = self.ctl.call("signing-result", {"job": jid, **r}, timeout=60)
            if st != 200:
                job.say(f"the controller did not take the answer: {(got or {}).get('error') or st}\n")
            return st == 200
        enrolled = str(self.state.get("user") or "")
        if os.geteuid() != 0 or not enrolled or enrolled == "root" or enrolled == self.session_account():
            why = ("jobs and Claude sessions run as one account on this node, so a session could read "
                   "the key while it is used: sign on a node provisioned as a sandbox")
            job.say(f"refused: {why}\n")
            answer({"error": why})
            return "failed", 77
        op = str(spec.get("op") or "")
        if op not in ("inspect", "generate", "wrap", "rotate", "release"):
            job.say("refused: a sign-key job is inspect, generate, wrap, rotate or release\n")
            return "failed", 64
        tl, missing = keyops.tools(tc_root(self.state), op in ("rotate", "release"))
        if missing:
            job.say(f"no {missing} on this node: install it from the Library\n")
            answer({"missing": missing})
            return "failed", 69
        env = dict(sdk_env(self.state), **tl["env"])
        who = self.drop_privileges(env)
        work = _sign_work("key", jid)
        kw = {"work": work, "env": env, "who": who}
        try:
            os.makedirs(work, mode=0o700, exist_ok=True)
            os.chmod(work, 0o700)
            # The APK fetched while the folder is root's alone, the folder
            # given to the account only then (as a sign job's).
            package, src = "", os.path.join(work, "in.apk")
            if op == "release":
                st, _ = self.ctl.fetch(f"file?job={jid}&path=release.apk", src)
                if st != 200:
                    job.say(f"could not fetch the APK from the controller ({st})\n")
                    answer({"error": f"the node could not fetch the APK from the controller ({st})"})
                    return "failed", 69
                if who:
                    os.chown(src, who["user"], who["group"])
            if who:
                os.chown(work, who["user"], who["group"])
            if op == "release":
                package = keyops.package_of(tl["aapt2"], src, **kw)
                if package:
                    job.say(f"the APK is {package}\n")
            st, k = self.ctl.call("signing-key", {"job": jid, "package": package}, timeout=30)
            if st != 200 or not isinstance(k, dict):
                why = (k or {}).get("error") if isinstance(k, dict) else ""
                job.say(f"the controller handed nothing over: {why or st}\n")
                answer({"error": why or f"the controller handed nothing over ({st})"})
                return "failed", 69

            def raw(d):
                return dict(d, keystore=base64.b64decode(d.get("keystore") or ""))
            b64 = lambda b: base64.b64encode(b).decode()   # noqa: E731
            job.say(f"{op} on this node\n")
            out, why = {}, ""
            if op == "inspect":
                alias, kind, sha, why = keyops.inspect(tl["keytool"], base64.b64decode(k.get("keystore") or ""),
                                                       str(k.get("store_pass") or ""), str(k.get("alias") or ""), **kw)
                out = {"alias": alias, "type": kind, "sha256": sha}
            elif op == "generate":
                pw = str(k.get("password") or "")
                blob, why = keyops.generate(tl["keytool"], str(k.get("alias") or ""), str(k.get("cn") or ""), pw, **kw)
                if not why:
                    alias, kind, sha, why = keyops.inspect(tl["keytool"], blob, pw, str(k.get("alias") or ""), **kw)
                    out = {"keystore": b64(blob), "alias": alias, "type": kind, "sha256": sha}
            elif op == "wrap":
                blob, why = keyops.wrap(tl["keytool"], base64.b64decode(k.get("keystore") or ""),
                                        str(k.get("store_pass") or ""), str(k.get("key_pass") or ""),
                                        str(k.get("alias") or ""), str(k.get("new_pass") or ""), **kw)
                out = {"keystore": b64(blob)}
            elif op == "rotate":
                proof, why = keyops.rotate(tl["apksigner"], raw(k.get("old") or {}), raw(k.get("new") or {}), **kw)
                out = {"lineage": b64(proof)}
            else:
                prev = k.get("previous")
                signed = os.path.join(work, "out.apk")
                got, why = keyops.sign_apk(tl, src, signed, raw(k), raw(prev) if prev else None,
                                           base64.b64decode(k.get("lineage") or ""), **kw)
                if not why:
                    with fs_holds(who):
                        st, r = self.ctl.upload(f"signing-put?job={jid}", signed)
                    if st != 200 or (r or {}).get("error"):
                        why = f"the signed APK did not reach the controller: {(r or {}).get('error') or st}"
                    out = {**got, "key": k.get("key") or "", "package": package,
                           "rotated_from": (prev or {}).get("key") or ""}
            if why:
                job.say(f"{op} failed: {why}\n")
                answer({"error": why})
                return "failed", 1
            if not answer(out):
                return "failed", 1
            job.say(f"{op} done\n")
            return "succeeded", 0
        finally:
            shutil.rmtree(work, ignore_errors=True)

    def image(self, job, spec):
        """`aerie emu image add|remove ID`: an Android system image onto this
        node's toolchain store, or off it. Not a toolchain (it exists at
        every API level at once), but it lives on the same store and goes
        through the same bundle, account and one-at-a-time rule, so this is
        toolchain for one id, or for several in turn: the Emulator page's
        Install selected sends the ticked ones as `images`, and the
        first that fails ends the job, as a toolchain install does. Nothing
        on PATH moves, so no session renew."""
        store = tc_root(self.state)
        if not store:
            job.say("refused: this node has no toolchain store, which is where images live\n")
            return "failed", 78
        action = spec.get("action")
        ids = [re.sub(r"[^A-Za-z0-9;._-]", "", str(i or ""))
               for i in (spec.get("images") or [])][:20]
        ids = [i for i in ids if i]
        if action not in ("add", "remove") or not ids:
            job.say("refused: an image job adds or removes named system images\n")
            return "failed", 64
        who = self.drop_privileges({})
        into = self.bundle(job, who)
        if not into:
            return "failed", 69
        st_, code = "succeeded", 0
        for iid in ids:
            job.step(iid)
            job.say(f"== aerie emu image {action} {iid}\n")
            st_, code = job.exec({"argv": ["bash", os.path.join(into, "scripts", "aerie"),
                                            "emu", "image", action, iid],
                                   "cwd": store, "timeout": spec.get("step_timeout") or spec.get("timeout") or 3600,
                                   "env": sdk_env(self.state)})
            if st_ != "succeeded":
                break
        self.hello()
        return st_, code

    def _system_deps(self, job, name, into):
        """A recipe's `system.apt` (or `system.dnf`, on the RHEL family)
        packages, from the catalog the bundle
        carries: installed here, as root, on a node this agent may
        administer (the sandbox stamp; roadmap #23 refines it to a class);
        named and left to the owner anywhere else. The recipe itself runs
        as the job account, which is why this cannot be part of it.
        Playwright's browsers launched from the store and died on
        libatk-1.0.so.0 behind a stack that said the browser had closed.
        False when the install was tried and failed; a missing package on a
        node this cannot administer is a warning, not a refusal: the
        download is still worth having, and the tool names what is missing
        when it is used. The catalog read is root's own copy where this
        agent is root (root_catalog), and a recipe naming anything that is
        not a package's name has none of its packages installed."""
        cat = root_catalog(into)
        fam, query, install = pkg_backend()
        bad = sysdeps_refused(cat, name, fam)
        if bad:
            job.say(f"refused: {name}'s recipe names a system package that is not a package's name ({bad[0][:60]!r})\n")
            return False
        missing, other = sysdeps_missing(cat, name, fam, query)
        # Which family this machine is decides which list applies. A recipe
        # that names packages for the other family only is not wrong, it is
        # incomplete for this node: say so with the names it does have, so
        # the owner can find their equivalents, and carry on to the recipe.
        if other:
            job.say(f"{name} needs system packages its recipe names for {other[0]} only; "
                    f"this node's are its owner's to install; the {other[0]} names: "
                    f"{' '.join(other[1])}\n")
        if not missing:
            return True
        if not self.administers():
            job.say(f"{name} needs system packages this node's owner installs, "
                    f"not this agent, which does not administer the machine: "
                    f"{' '.join(missing)}\n")
            return True
        job.say(f"== system packages for {name}: {' '.join(missing)}\n")
        return self._install_system(job, name, fam, install, missing)

    def administers(self):
        """Whether this agent may install system packages here: root, on a
        node provisioned as a sandbox (the stamp). Anywhere else the machine is
        its owner's."""
        return os.geteuid() == 0 and os.access(SANDBOX_BIN, os.X_OK)

    def sysdeps(self, job, names, into):
        """Install the system packages the recipes already on the store need
        here, without touching the recipes. The store is a
        share, so a toolchain installed from one node is on every node that
        mounts it, while the libraries it needs are each machine's own: a
        node enrolled afterwards has dotnet and not libicu, and the only
        gesture that installed libicu was reinstalling dotnet onto the share
        for everybody. Named recipes, or every held one when none are."""
        cat = root_catalog(into)
        fam, query, install = pkg_backend()
        if not fam:
            job.say("refused: no package manager this agent knows is on this machine\n")
            return "failed", 78
        held = held_recipes(self.state, cat)
        want = [n for n in names if n in held] if names else held
        if names and not want:
            job.say(f"none of {' '.join(names)} is on this node's store, so nothing here needs anything\n")
            return "succeeded", 0
        needed, refused = {}, 0
        for name in want:
            bad = sysdeps_refused(cat, name, fam)
            if bad:
                job.say(f"refused: {name}'s recipe names a system package that is not a package's name ({bad[0][:60]!r})\n")
                refused += 1
                continue
            missing, other = sysdeps_missing(cat, name, fam, query)
            if other:
                job.say(f"{name}: its recipe names packages for {other[0]} only, not {fam}; "
                        f"the {other[0]} names: {' '.join(other[1])}\n")
            if missing:
                needed[name] = missing
        if not needed:
            if refused:
                return "failed", 65
            job.say(f"every system package the held recipes need is installed here ({fam})\n")
            return "succeeded", 0
        if not self.administers():
            job.say("refused: this agent does not administer the machine, so its owner "
                    "installs these: "
                    + "; ".join(f"{n}: {' '.join(m)}" for n, m in needed.items()) + "\n")
            return "failed", 77
        bad = refused
        for name, missing in needed.items():
            job.step(name)
            job.say(f"== system packages for {name}: {' '.join(missing)}\n")
            if not self._install_system(job, name, fam, install, missing):
                bad += 1
        self.hello()
        if bad:
            job.say(f"{bad} of {len(needed) + refused} did not install\n")
            return "failed", 1
        return "succeeded", 0

    def _install_system(self, job, name, fam, install, missing):
        """The package manager, as root, handed `missing` after `--`: every
        one a package's name (pkg_name_ok) or none of them is installed."""
        bad = [m for m in missing if not pkg_name_ok(fam, m)]
        if bad:
            job.say(f"refused: {name}'s recipe names a system package that is not a package's name ({bad[0][:60]!r})\n")
            return False
        env = dict(os.environ, DEBIAN_FRONTEND="noninteractive")
        try:
            # emerge builds from source: fifteen minutes is a package
            # manager's clock, not a compiler's.
            p = subprocess.run([*install, "--", *missing], env=env, capture_output=True, text=True, cwd="/",
                               timeout=4 * 3600 if fam == "emerge" else 900, check=False)
        except (OSError, subprocess.SubprocessError) as e:
            job.say(f"{install[0]}: {e}\n")
            return False
        if p.returncode != 0:
            job.say((p.stdout or "")[-2000:] + (p.stderr or "")[-2000:])
            job.say(f"{name}: its system packages did not install (exit {p.returncode})\n")
            return False
        return True
