"""Behind every relayed verb on a node (bb_relay in bb, roadmap #24): the same
words sent to the controller's /api/v1/bb with the session's token, the
controller's own aerie run in this project's tree, and what it printed printed
here, with its exit code. A git verb's network half ran there, in a
repository of its own, and what this tree needs from it is applied
here, as this session.

Arguments: the auth header, then the bb words. AERIE_RELAY_PROJECT is the
project they are about.
"""
import os
import sys
from say import SAY

import bbapi


auth, *argv = sys.argv[1:]
auth = auth or os.environ.get("AERIE_AUTH_HEADER", "")
project = os.environ.get("AERIE_RELAY_PROJECT", "")
# A verb that reads or changes the project's tree, which on the controller is
# its own copy: on a node holding a synced copy, what was saved here
# goes up first, and what the verb changed comes back down before it is used.
# A bug's close names the commit that fixed it: the one asked for,
# or the tree's own when it is clean, read off the controller's copy, which
# a commit made here a moment ago had not reached.
TREE = {"git", "version", "changelog"}
# How long this side waits for the controller's answer: past the longest it
# can take, a slot's wait (bbrelay.SLOT_WAIT_S) and the verb's own limit
# (bbrelay.RELAY_S, RELAY_LONG_S for a release or a rehearsal), so its own
# sentence comes back. This side gave up at 200 s and 960 s, before it did:
# a write that landed was reported as timed out with exit 1, and
# asked again it was made twice.
WAIT_S = 120 + 180 + 30
WAIT_LONG_S = 120 + 900 + 30
tree = bool(project) and bool(argv) and (argv[0] in TREE or argv[:2] in (["bug", "fix"], ["bug", "fixed-in"]))
if tree:
    import syncwait
    if not syncwait.up(project) and argv[0] == "git":
        sys.exit(f"{SAY} ERROR: not sent: the changes above have not reached the controller's copy "
                 "of this space, and git there would act on the older tree. Nothing was sent; the copy "
                 "goes on catching up by itself, so run the same command again in a few minutes")
# The tree a tree verb is about: where the caller stands, or, standing in the
# project's own directory, the tree AERIE_REPO names, as preflight and the test
# runner read it.
here = os.getcwd()
_repo = os.environ.get("AERIE_REPO", "")
if tree and _repo and os.path.isdir(_repo) and os.path.realpath(here) == os.path.realpath(
        os.path.join(os.environ.get("WORKSPACE", "/workspace"), project)):
    here = _repo
# A records file (aerie bug add --from FILE, aerie roadmap add --from FILE)
# is read here, where the session wrote it, and sent as the verb's stdin: the
# controller's copy of the tree holds no file in dist/ or /tmp, and the read
# there said No such file for one that was here.
stdin = src = None
if argv[:1] in (["bug"], ["roadmap"]) and "add" in argv and "--from" in argv:
    i = argv.index("--from")
    if i + 1 < len(argv) and argv[i + 1] != "-":
        src = argv[i + 1]
        try:
            with open(src, encoding="utf-8") as f:
                stdin = f.read(1_000_001)
        except OSError as e:
            sys.exit(f"{SAY} ERROR: {src}: {e.strerror or e}")
        if len(stdin) > 1_000_000:
            sys.exit(f"{SAY} ERROR: {src} is over a megabyte: nothing was added. Split its records into "
                     "several files and add each")
        argv = argv[:i + 1] + ["-"] + argv[i + 2:]
r = bbapi.call("/api/v1/bb", {"argv": argv, "project": project,
                              "cwd": here,
                              # The session API this command speaks, for a
                              # verb whose answer changed with it.
                              "api": bbapi.CLI_API,
                              **({"stdin": stdin} if stdin is not None else {}),
                              # A session of any coding agent: Claude
                              # Code sets CLAUDECODE, bb-tty's launcher sets
                              # AERIE_AGENT for every agent, and which one rides
                              # along for the record to name.
                              "from": "session" if os.environ.get("CLAUDECODE") or os.environ.get("AERIE_AGENT") else "operator",
                              "agent": os.environ.get("AERIE_AGENT", "")},
               # Past the controller's own limit for the verb (bbrelay.relay_limit),
               # so its sentence comes back rather than this side's timeout.
               auth=auth, timeout=WAIT_LONG_S if argv[:1] == ["version"] and any(a in ("release", "rehearse") for a in argv[1:]) else WAIT_S)
if r.get("error") and "code" not in r:
    # A records file the controller would not take whole: what to do about
    # it, where "body too large" names neither the file nor a way on.
    if src and "too large" in str(r["error"]):
        sys.exit(f"{SAY} ERROR: {src} is too large to send to the controller in one piece "
                 f"({os.path.getsize(src):,} bytes): nothing was added. Split its records into several "
                 "files and add each")
    # The controller's own sentence, and nothing of how it traveled.
    sys.exit(f"{SAY} ERROR: {r['error']}")
if r.get("held"):
    # A push held for a person: the flagged lines wait on the bell,
    # and this waits on the answer the way aerie root run does; an approval
    # ran the push on the controller, and its outcome is what to print and
    # apply here.
    import waits
    sys.stderr.write(r.get("err") or "")
    sys.stderr.flush()
    o = waits.outcome(auth, r["held"], "the push was denied: the flagged lines were read and not approved")
    r = {"code": o.get("code") or 0, "out": o.get("out") or "", "err": "", "apply": o.get("apply")}
if tree and r.get("sync_rev"):
    syncwait.down(project, r["sync_rev"])
sys.stdout.write(r.get("out") or "")
sys.stderr.write(r.get("err") or "")
# A verb the controller ended (its time limit) printed nothing of its own:
# the controller's sentence is the only word of why.
if r.get("error") and not (r.get("out") or r.get("err")):
    sys.stderr.write(f"{SAY} ERROR: {r['error']}\n")
sys.stdout.flush()
sys.stderr.flush()
code = int(r.get("code") or 0)
ap = r.get("apply") if code == 0 else None
if isinstance(ap, dict):
    # git's network half ran on the controller, in a repository of its own;
    # what this tree needs from it happens here, as this session:
    # the objects a fetch brought, the refs that moved, an upstream a push -u
    # set, and the merge or rebase that finishes a pull.
    import contextlib, subprocess                               # noqa: E401
    def git(*args, text=None):
        return subprocess.run(["git", *args], input=text, capture_output=text is not None,
                              text=True, check=False)
    bundle = ap.get("bundle") or ""
    if bundle:
        u = subprocess.run(["git", "bundle", "unbundle", bundle], capture_output=True, text=True, check=False)
        with contextlib.suppress(OSError):
            os.remove(bundle)
        if u.returncode:
            sys.exit(f"{u.stderr}{SAY} ERROR: the objects the controller fetched did not go into this tree")
    # The branch this tree has checked out moves by a fast-forward, which
    # brings the index and the files with it: update-ref moved the branch
    # alone, and the next commit carried the files as they were back over
    # what the controller committed (a release's changelog section
    # undone by the commit after).
    here = git("symbolic-ref", "-q", "HEAD", text="").stdout.strip()
    ff = [v for n, v in ap.get("refs") or [] if n == here and v]
    lines = "".join(f"update {n} {v}\n" if v else f"delete {n}\n" for n, v in ap.get("refs") or []
                    if not (here and n == here and v))
    if ff and git("rev-parse", "HEAD", text="").stdout.strip() != ff[0]:
        if subprocess.run(["git", "merge", "--ff-only", "-q", ff[0]], check=False).returncode:
            sys.exit(f"{SAY} ERROR: {here} moved on the controller to {ff[0][:9]}, and this tree could not "
                     "follow it by a fast-forward (a change here in the way, or the branch moved here too): "
                     f"commit or stash, then git merge --ff-only {ff[0][:9]}")
    if lines:
        u = git("update-ref", "--stdin", text=lines)
        if u.returncode:
            sys.exit(f"{u.stderr}{SAY} ERROR: the refs the controller moved did not move here")
    for branch, remote, merge in ap.get("upstream") or []:
        git("config", f"branch.{branch}.remote", remote)
        git("config", f"branch.{branch}.merge", merge)
    m = ap.get("merge")
    if isinstance(m, dict) and m.get("ref"):
        mode = m.get("mode") or ""
        if not mode:
            ask = lambda k: git("config", "--type=bool", "--get", k, text="").stdout.strip()  # noqa: E731
            mode = "rebase" if "true" in (ask(f"branch.{m.get('branch')}.rebase"), ask("pull.rebase")) else "merge"
        step = (["rebase", m["ref"]] if mode == "rebase"
                else ["merge", "--no-edit", *(["--ff-only"] if mode == "ff-only" else []), m["ref"]])
        code = subprocess.run(["git", *step], check=False).returncode
# A push sends the controller's copy of this tree, so a commit made here that
# had not reached it was left out, and pushed again said "Everything
# up-to-date". A plain push (no refspec) of the branch checked out is
# held to this tree's HEAD: behind it, said and failed.
pos = [a for a in argv[2:] if not a.startswith("-")] if argv[:2] == ["git", "push"] else None
if tree and code == 0 and pos is not None and len(pos) <= 1:
    import subprocess

    def rev(*a):
        return subprocess.run(["git", "rev-parse", "-q", "--verify", *a], capture_output=True, text=True,
                              check=False).stdout.strip()
    head, pushed = rev("HEAD"), rev("@{upstream}")
    if head and pushed and head != pushed and not subprocess.run(
            ["git", "merge-base", "--is-ancestor", head, pushed], capture_output=True, check=False).returncode == 0:
        sys.exit(f"{SAY} ERROR: the controller pushed {pushed[:9]}, and this tree is at {head[:9]}: "
                 "what was committed here since had not reached the controller's copy. "
                 "The copy goes on catching up by itself: run aerie git push again in a few minutes")
sys.exit(code)
