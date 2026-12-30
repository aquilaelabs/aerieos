"""The bb relay: a bb verb from a session on a NODE, run here (roadmap #24).

The notebook, the settings, the registry and the version policy all live in
this container's /config, and a node keeps none of it. So a session over
there does not carry copies of the modules that read them: it sends the
words (`roadmap add "..."`, `bug show 3`, `version --file`) with its own
token, and this runs the same bb it would have run here, in the same tree
(the original of the node's synced copy, at /workspace on both sides, which
is what makes `cwd` meaningful), and hands back what it printed. One implementation
of every verb.

WHAT THE TOKEN DECIDES. A session token stands for one project with user
rights; the relay refuses a request naming another, and every verb runs
with that project pinned into the environment, so `aerie roadmap` cannot be
pointed elsewhere by a working directory. A person's credential (an
operator at a node's console) is held to the same rule the page holds them
to: a project on their list.

WHAT IT RUNS. Only the verbs bb itself relays (AERIE_RELAY_VERBS in
scripts/aerie, read from the same file as VERBS below): the notebook, the
settings, the registry, the version and changelog, the findings. Not `sdk`,
`emu`, `run`, `build`: those answer for the machine the session is on, and
relaying them would make a node's session act on this container, which is
the very thing roadmap #24 exists to end. Not `users`, `dashboard`, `lint`:
nothing that administers this box. The audit row at the top of POST
records the argv with the principal, like every other mutation.

The server holds the door: a signed-in caller before admit(), and the
account's `aerie` right on the project between admit() and run(). Which words
travel, whose project a token names and what a session may push are this
module's; both answer (payload, status).
"""
import atexit
import sys
import os
import shutil
import subprocess
import tempfile
import threading
from pathlib import Path

import agents
import gitcreds
sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product
from fields import field
import refusals

HERE = Path(__file__).resolve().parent

# The bb verbs a session on a node may run HERE through /api/v1/bb (roadmap
# #24): the ones whose state is this container's, git's network half among
# them (docs/nodes.md §20: the keys are here and the tree is the share). One
# list, in lib/relay-verbs, read by bb on the node and by this side, so a
# verb cannot be added to one and not the other.
VERBS = frozenset((HERE.parent / "lib" / "relay-verbs").read_text().split())

# The variables a verb's own override of its project rides in, beside
# AERIE_PROJECT: the relayed aerie is handed the project in every one. The
# list is AERIE_PROJECT_VARS in scripts/aerie, which `aerie -p` sets and
# bb_relay reads on the node's side: a name added there is added here.
PROJECT_VARS = ("AERIE_ROADMAP_PROJECT", "AERIE_BUG_PROJECT", "AERIE_VERSION_PROJECT",
                "AERIE_TESTS_PROJECT", "AERIE_CILOG_PROJECT", "AERIE_FINDINGS_PROJECT")

# The agents' rows as a file, for the process a relayed verb runs in.
_rows_kept = {"text": None, "path": ""}
_rows_lock = threading.Lock()


def agent_rows_file():
    """This controller's agent rows in a file, its path: what a relayed
    verb's process is handed as a node is handed its bundle's
    (AERIE_AGENTS_JSON, agentids.rows_file). The agents are made in the
    server from the packs it keeps (agents.computed), and a verb runs in a
    process of its own, which had none: a record a session made never named
    its agent, and a briefing never said which agent it was for. Written
    again when the rows are other ones, in place of the last in one move,
    so a verb that is reading meets a whole file."""
    text = agents.rows_json()
    with _rows_lock:
        if text != _rows_kept["text"] or not os.path.isfile(_rows_kept["path"]):
            if not _rows_kept["path"] or not os.path.isdir(os.path.dirname(_rows_kept["path"])):
                d = tempfile.mkdtemp(prefix=f"{product.SLUG}-relay-")
                atexit.register(shutil.rmtree, d, ignore_errors=True)
                _rows_kept["path"] = os.path.join(d, "agents.json")
            tmp = _rows_kept["path"] + ".new"
            with open(tmp, "w", encoding="utf-8") as f:
                f.write(text)
            os.replace(tmp, _rows_kept["path"])
            _rows_kept["text"] = text
        return _rows_kept["path"]


# How many relayed bb verbs run at once, across every session.
_SLOTS = threading.BoundedSemaphore(8)
# How long a verb waits here for a slot before it is turned away.
SLOT_WAIT_S = 120

# The server's, handed over by configure(): the account store, the
# projects' push rights and settings, git's network half, and where the
# projects and this controller's state are.
users = None
projects = None
prefs = None
gitrelay = None
# registry.py: a shown name to the directory it is.
registry = None
phone = None          # the asks: a held push waits on the bell there
pushscan = None
forgeaccess = None    # the project's On the git host settings
WORKSPACE = None
STATE = None


def configure(**deps):
    globals().update(deps)


# The most words one relayed command carries. Beyond it the command is
# refused whole: cut short, a verb ran as a different command, a
# roadmap add losing its last steps or keeping a --step with nothing after it.
MAX_WORDS = 1024


def _argv(req):
    return [str(a) for a in (req.get("argv") or []) if isinstance(a, (str, int))]


# The relayed words a session may send about a project it READS: each verb
# with the forms of it that only look. Anything not listed is a write, or a
# verb that acts on the project's machines, and is refused by name.
READ_FORMS = {
    "roadmap": ("", "list", "ls", "--target", "--full", "show", "history", "pending", "refs"),
    "bug": ("", "list", "ls", "all", "show", "find", "history", "pending"),
    "rules": ("", "show", "history", "pending"),
    "tests": ("", "show", "drift", "flagged", "projection", "last", "log"),
    "history": None,                    # every form reads
    "version": ("", "policy", "--list", "--semver", "--code", "--quad",
                "--win", "--moz", "--msi", "--pep440", "--file"),
    "changelog": ("", "unreleased"),
    "findings": ("", "history", "--level", "--find"),
    "catchup": None,
    "preamble": None,
    "settings": ("",),
}
# What a verb takes out of its words wherever it stands, before it reads
# which form it was asked for, with how many words each takes after it: the
# output's format (dash.format_flag) and a component's directory (the
# version's and the changelog's --for). The door reads the words the same
# way. Judged by the first word as it was sent, a write stood behind one of
# these: from a session on a space that only reads another, `roadmap --json
# add ...` added an item there, `rules --json add ...` a house rule its
# sessions are then briefed with, and `version --for . bump minor` moved
# its version.
_TAKEN_OUT = {"--json": 0, "--format": 1, "--for": 1}
# The verbs that look past their first word for what to do (the version's
# scans every word for release and --edit): a read of one is its one word.
_ONE_WORD = ("version", "changelog", "settings")


def _as_read(argv):
    """The words after the verb as the verb itself will read them: with the
    format's flags and --for, and what each takes, left out."""
    out, i = [], 1
    while i < len(argv):
        w = str(argv[i])
        if w.startswith("--format="):
            i += 1
        elif w in _TAKEN_OUT:
            i += 1 + _TAKEN_OUT[w]
        else:
            out.append(w)
            i += 1
    return out


def _not_a_read(argv):
    """Why these words are not a read of a project, or "" when they are."""
    verb = argv[0] if argv else ""
    forms = READ_FORMS.get(verb, ())
    if forms is None:
        return ""
    words = _as_read(argv)
    first = words[0] if words else ""
    if verb in READ_FORMS and first in forms and not (verb in _ONE_WORD and len(words) > 1):
        return ""
    if verb in READ_FORMS:
        said = first if first not in forms else " ".join(words)
        return (f"aerie {verb} {said} would change it, and a session on the space "
                f"that reads it only reads")
    return f"aerie {verb} acts on the space's own machines, and reading it does not"


def moves_the_tree(argv):
    """Whether a relayed verb may have changed the controller's copy of the
    tree, which its synced nodes are then sent: git, and the version and the
    changelog where they were asked to do more than say. A look at either had
    the session wait for its own copy to catch up with a change nobody made."""
    argv = [str(a) for a in argv or []]
    return argv[:1] == ["git"] or (argv[:1] in (["version"], ["changelog"]) and bool(_not_a_read(argv)))


def admit(me, req):
    """(project, None) when the relay's own rules let this caller send these
    words for that project, and (None, (payload, status)) when they do not:
    a verb that is not relayed, a token naming another project, git with no
    author, a name that is not a project."""
    argv = _argv(req)
    if len(argv) > MAX_WORDS:
        return None, ({"error": f"aerie {argv[0]} sent {len(argv)} words, and a relayed command "
                                f"carries {MAX_WORDS} at most: split it into several"}, 400)
    if not argv or argv[0] not in VERBS:
        return None, ({"error": f"aerie {argv[0] if argv else ''} is not relayed: "
                       "it answers for the machine the session is on"}, 400)
    # A rule's check is a command, and a session may write its own rule's
    # check, so it runs on the machine the session is on and never here.
    # A node's bb keeps it local; this refuses one sent anyway.
    if argv[:2] == ["rules", "check"]:
        return None, ({"error": "aerie rules check runs on the machine the session is on, "
                                "not on the controller: run it there"}, 400)
    # A new install's setup from a shell: an administrator's, at the
    # controller. Each verb refuses a session itself; this refuses it here as
    # well, whatever the verb does, so nothing a session sends sets a
    # project's node or mints a node's token.
    if me.get("session") and (argv[:2] in (["nodes", "enroll-token"], ["settings", "node"])):
        return None, ({"error": f"aerie {' '.join(argv[:2])} is an administrator's, from a shell on the "
                                "controller, never a session's"}, 403)
    # `aerie findings --all` means every project in the scanner's report, and
    # the report covers the whole share. The rest of this door keeps a
    # session inside its own project; this flag walks straight out of it,
    # and the reports live on the CONTROLLER, so a node's session cannot
    # read them any other way and this is the only place to say no.
    # Measured from a session, not supposed: it listed file paths out of
    # three other projects' trees. Without the flag the same command
    # answers for its own project, which is what a session wants anyway.
    if me.get("session") and argv[:1] == ["findings"] \
            and any(a in ("-a", "--all") for a in argv[1:]):
        return None, ({"error": "aerie findings --all reads every space in the report, "
                                "and a session reads its own: run it without --all"}, 403)
    project = field(req, "project") or me.get("session") or ""
    # A shown name is taken for its directory: the person names
    # projects as the dashboard shows them, and a session repeats that name.
    if project and not (WORKSPACE / project).is_dir() and registry:
        project = registry.resolve(project) or project
    if me.get("session") and project != me["session"]:
        # A project this session's own reads (prefs.reads): the reading
        # words go through and every other refuses by name, here rather
        # than in each verb, because the relayed bb runs on the controller
        # with a token for the project it is asked about.
        # Each by the name the dashboard shows, not its directory.
        shown = lambda d: (registry.label(d) if registry else "") or d  # noqa: E731
        if project in (me.get("reads") or []):
            why = _not_a_read(argv)
            if why:
                return None, ({"error": f"{shown(project)} is read-only from a session on "
                                        f"{shown(me['session'])}: {why}"}, 403)
        else:
            # Said by name: "this session's token is
            # for another project" sent a session guessing at spellings, and
            # read the same for a project that does not exist.
            if not project or not (WORKSPACE / project).is_dir():
                return None, ({"error": f"there is no space called {project}"}, 400)
            return None, ({"error": f"{shown(me['session'])} does not read {shown(project)}: its owner adds it "
                                    f"under Reads in {shown(me['session'])}'s settings, and a session "
                                    "started after that sees it"}, 403)
    # git's network half runs under the account's author like everything
    # else it does with a repository: none set, none run. Push, fetch and
    # pull write with git, and git wants an author; a policy read and an
    # ls-remote do not. Asked WITH the project, so an author set for
    # one repository alone is enough even when the Profile has none, and
    # asked BEFORE the project is checked for being one, so a request that
    # names no project still hears the useful half rather than "not a
    # project": having no author is the answer either way.
    if argv and argv[0] == "git" and argv[1:2] not in (["policy"], ["ls-remote"]) \
            and users.whose(me) and not users.git_ready(me, project):
        return None, ({"error": "no name and email for commits yet: set them on your "
                                "Profile (the gear in the dashboard's header), or for "
                                "this space alone on its notebook's Settings"}, 403)
    if not project or (WORKSPACE / project).name != project \
            or not (WORKSPACE / project).is_dir():
        return None, ({"error": refusals.NO_SPACE}, 400)
    return project, None


def tree_of(project, want):
    """The tree a relayed verb runs in, and whether it is the one asked for:
    the project directory, or one of its worktrees on the share. Anything
    else (a path outside the share, a sibling project, a node's own /tmp)
    runs in the project directory instead of being trusted, and says so."""
    home = WORKSPACE / project
    if not want.startswith("/"):
        return home, True
    real = Path(want).resolve()
    mine = home.resolve()
    trees = (WORKSPACE / ".worktrees" / project).resolve()
    if real.is_dir() and (real == mine or mine in real.parents or trees in real.parents):
        return real, True
    # The space's own folder under a node's root (its synced copy, which the
    # controller's copy stands for and which syncs back down) is the tree
    # asked for; a worktree, or anywhere else, is not.
    parts = Path(want).parts
    if project in parts:
        i = len(parts) - 1 - parts[::-1].index(project)
        if i == 0 or parts[i - 1] != ".worktrees":
            return home, True
    return home, False


def run(me, req, project):
    """Run the words for the project admit() named, once the server has
    asked the account's `aerie` right on it: a git verb's own refusals first
    (no push rights, a session's push against the project's git policy),
    then git's network half through gitrelay or the verb through bb."""
    argv = _argv(req)
    # Push rights first, for everybody: a project cloned without them
    # does not push, whatever its tree says. The refusing pre-push hook
    # in a read-only clone is a file a session can change, so this is
    # the check that holds, the same one the Git view makes.
    if argv[:1] == ["git"] and argv[1:2] and argv[1] in gitrelay.VERBS and gitrelay.bad_args(argv[2:]):
        return {"error": gitrelay.bad_args(argv[2:])}, 400
    if argv[:2] == ["git", "push"] and not projects.may_push(project):
        return {"error": "this space has no push rights: the operator grants them "
                         "in the clone dialog or with Link to a git host on its Spaces page; "
                         "aerie git policy says so first"}, 403
    # ...and one whose Authentication is Off (an https remote with no
    # credential) pushes nowhere, said at once: such a push ran on into the
    # host and said nothing for minutes (report #131).
    if argv[:2] == ["git", "push"] and projects.remote_auth(WORKSPACE / project, project) == "none":
        return {"error": "this space's Authentication is Off, so it pushes nowhere: its owner picks Each person's token "
                         "(or Deploy key) under Repository in its notebook's Settings and saves; nothing needs linking again"}, 403
    cwd, kept = tree_of(project, str(req.get("cwd") or ""))
    # A verb that writes the tree it is asked from is never answered in
    # another: asked from a worktree the controller cannot see (one in a
    # node's /tmp), aerie changelog add wrote its line into the project
    # directory and said it had logged it.
    if not kept and argv[:2] == ["changelog", "add"]:
        return {"error": f"{req.get('cwd')} is not on the share the controller reads, so its CHANGELOG.md is not "
                         f"written from here: run it in /workspace/{project} or a worktree under "
                         f"/workspace/.worktrees/{project}"}, 400
    # ...and under the project's git policy (the Git view):
    # a session may push its own branch unless told not to, and may not
    # push to main unless told it may. Judged here because here is
    # where the push runs; a local commit or merge is not this door's.
    if argv and argv[0] == "git" and argv[1:2] == ["push"] and me.get("session"):
        pol = prefs.get(project)["gitpol"]
        if pol.get("push") == "deny":
            return {"error": "this space's git policy does not let a session "
                             "push; the operator pushes from the Git view"}, 403
        # Read out of the tree's files, never by running git in it,
        # and out of the tree the push would RUN in, which is a worktree
        # as readily as the project directory.
        try:
            head, main, local = gitrelay.tree_refs(project, cwd)
        except gitrelay.Refused as e:
            return {"error": str(e)}, 400
        # Judged against what the push would WRITE, rather than against
        # whether the word `main` appears somewhere in the arguments.
        # Under the old reading everything that was not spelled
        # `main` went through, so "its own branch" also bought a session
        # every other branch on that remote and the right to delete them.
        #
        # A branch THIS TREE HAS is the line, rather than the one branch
        # HEAD is on: a session pushes a branch it is not standing on
        # often enough (after a merge, from a worktree, tidying up) that
        # the stricter reading refuses ordinary work, and it buys little,
        # since a name that is only on the remote is the one a session has
        # no business writing.
        plan = gitrelay.push_plan(argv[2:], head)
        if plan["deletes"]:
            return {"error": "a session pushes work; it does not take work away. "
                             f"Removing {', '.join(plan['deletes'])} from the remote "
                             "is the operator's, from the Git view or the git host"}, 403
        if plan["every"] or plan["tags"]:
            # Named rather than described: --follow-tags sends the
            # annotated tags a push reaches, not every tag, and a refusal
            # that says otherwise is a refusal somebody has to check.
            flag = next((f for f in ("--all", "--tags", "--follow-tags") if f in argv[2:]), "that")
            what = ("writes every branch at once" if plan["every"]
                    else "sends tags, and a tag is a release's name here")
            return {"error": f"{flag} {what}; a session pushes the branches it has, "
                             f"one at a time. Name {head} instead"}, 403
        held = gitrelay.protected(project, cwd)
        for dest in plan["dests"]:
            if gitrelay.odd_dest(dest):
                return {"error": f"{dest} names a ref by its path, which a session's push does not: "
                                 f"name the branch plainly. Push {head} and say what you want done with it"}, 403
            if dest == main or dest in held:
                if pol.get("main") != "allow":
                    return {"error": f"this space's git policy does not let a session "
                                     f"push to {dest}; push your branch and say so, "
                                     "and the operator merges from the Git view"}, 403
            elif dest not in local and (dest.startswith("refs/tags/")
                                        or dest in gitrelay.tree_tags(project, cwd)):
                return {"error": f"{dest.removeprefix('refs/tags/')} is a tag, and a tag is a "
                                 "release's name here: aerie version release pushes it, and "
                                 "releasing again finishes one whose push failed"}, 403
            elif dest not in local:
                return {"error": f"this space's git policy lets a session push its own "
                                 f"branches, and there is no {dest} in this tree: that "
                                 "name is on the remote or nowhere, and either way it is "
                                 f"not this session's to write. Push {head} and say what "
                                 "you want done with it"}, 403
    env = {k: v for k, v in os.environ.items() if k != "DASHBOARD_AUTH"}
    env.update(dict.fromkeys(PROJECT_VARS, project))
    env.update({"AERIE_PROJECT": project,
                "DASHBOARD_STATE": str(STATE), "WORKSPACE": str(WORKSPACE),
                # ...for the account the session works for: minted with
                # none, every gate that asks whose a call is (the
                # diagnostics' debug grant, a person's own token) found
                # nobody behind it and refused, or took nobody's.
                "AERIE_TOKEN": users.mint_session(project, uid=users.whose(me)), "AERIE_RELAYED": "1",
                # The session API the asking command speaks (none said is
                # 1): a verb whose answer changed with a number answers an
                # older command as it did.
                "AERIE_CLI_API": str(req.get("api") if isinstance(req.get("api"), int) and not isinstance(req.get("api"), bool) and 0 < req.get("api") < 1000 else 1),
                f"{product.PREFIX}_ROLE": "controller",
                # The agents this controller has, for a process that makes
                # none of its own.
                "AERIE_AGENTS_JSON": agent_rows_file()})
    # Which seat the caller sits in, so a node's session is the same one
    # here: it is what says whether the roadmap has moved since that
    # session last read it, and whether a change was its own (#26, #27).
    # Only for a session token: a person at a node's console writes as a
    # person, and a person's writes are news to every session.
    if users.seat_of(me):
        env["AERIE_ACCOUNT_UID"] = users.seat_of(me)
    else:
        product.unset(env, "ACCOUNT_UID")
    if field(req, "from") == "session":
        env["CLAUDECODE"] = "1"
        # Which agent's session asked, for what its record names:
        # one of the agent table's, or none.
        ag = agents.get(field(req, "agent"))
        if ag:
            env["AERIE_AGENT"] = ag.id
        else:
            product.unset(env, "AGENT")
    else:
        env.pop("CLAUDECODE", None)
        product.unset(env, "AGENT")
    # git's network half never runs in the tree a session can write:
    # the controller does it in a repository of its own and
    # hands the tree's half back to the node's bb as `apply`.
    if argv[0] == "git" and argv[1:2] and argv[1] in gitrelay.VERBS:
        # A session's git is its person's, with their own token, while they
        # are signed in: signed out everywhere, aerie git waits for them,
        # and a project nobody signed in gave a token says so.
        u = gitcreds.usable(project, users.whose(me))
        # The project's git policy may turn the hold off (the Git view's
        # "Hold a push that looks sensitive"): the push then goes unread.
        hold = prefs.get(project)["gitpol"].get("scan") != "off"
        # A session's push is held to the project's Change CI workflow files:
        # a workflow it wrote runs with the repository's secrets.
        wf = not me.get("session") or not forgeaccess or forgeaccess.override(project).get("workflows") != "deny"
        r = gitrelay.run(project, str(cwd), argv[1], argv[2:], scan=hold, uid=users.whose(me),
                         token_why=u.get("why", ""), workflows=wf)
        if "error" in r:
            return r, 400
        if r.get("held"):
            # Lines that look like a secret or something private:
            # the push waits on a person, who reads them on the bell. The
            # node's bb waits on the ask the way aerie root run does, and the
            # push runs here when they approve, its apply handed back then.
            a = phone.ask_push(project, str(cwd), argv[2:], r["held"], read=r.get("read"),
                               # The person, by their account's name: a session's own
                               # reads session:SPACE, which told the session nothing.
                               asker_uid=users.whose(me), asker_name=(users.account_of(me) or {}).get("name") or me.get("name") or "",
                               asker_admin=users.is_admin(me))
            if a.get("error"):
                return {"error": a["error"]}, 400
            # Where each is, never what it says, so the session can tell the
            # person which lines and not push again meanwhile (a
            # session pushed three more times over a wait it was not told of).
            at = sorted({f"{f['path']}:{f['line']}" for f in r["held"] if f.get("path")})
            return {"held": a["id"], "code": 1, "out": "",
                    "err": f"{product.said} held: {pushscan.summary(r['held'])}"
                           + (f" ({', '.join(at[:8])}{', ...' if len(at) > 8 else ''})" if at else "")
                           + f". They wait on the bell for {a.get('to') or 'a person'} to approve "
                             "or deny; waiting up to 15 minutes. Tell the person in your reply which lines, and do "
                             "not push again meanwhile: the held push is the one that goes\n"}, 200
        return {"code": r["code"], **_cut(r["out"], r["err"]),
                **({"apply": r["apply"]} if r.get("apply") else {})}, 200
    # A few at a time: every relayed verb is a process of its own here, and
    # six sessions and two people writing at once was 129 of them started
    # together, each slowing the rest (68s for what took 8). The rest wait
    # their turn in this thread; a wait that long says the box is busy.
    if not _SLOTS.acquire(timeout=SLOT_WAIT_S):
        return {"error": "the controller is busy with other sessions' aerie; try again",
                "code": 75, "out": "", "err": ""}, 503
    limit = relay_limit(argv)
    try:
        # A records file the session's side read and sent, for the
        # verb's --from -; nothing for any other.
        stdin = req.get("stdin") if isinstance(req.get("stdin"), str) and "-" in argv else None
        if stdin is not None and len(stdin) > 1_000_000:
            return {"error": "a records file over a megabyte: split it into several", "code": 1, "out": "", "err": ""}, 413
        r = subprocess.run(["bash", str(HERE.parent / "aerie"), *argv], cwd=str(cwd),
                           env=env, capture_output=True, text=True, timeout=limit,
                           **({"input": stdin} if stdin is not None else {"stdin": subprocess.DEVNULL}))
    except subprocess.TimeoutExpired:
        return {"error": f"aerie {' '.join(argv[:2])} took longer than {limit // 60} minutes and was ended here: "
                         "what it had started on the controller may have gone on without it",
                "code": 124, "out": "", "err": ""}, 504
    except OSError as e:
        return {"error": str(e), "code": 1, "out": "", "err": ""}, 500
    finally:
        _SLOTS.release()
    return {"code": r.returncode, **_cut(r.stdout, r.stderr)}, 200


# How long a relayed verb may run here. Three minutes for any verb; a
# release or a rehearsal asks the controller to tag, push and publish, which
# alone may take its four (version-verbs.py waits 240 s), and ending it at
# three printed nothing and left the release half made.
RELAY_S = 180
RELAY_LONG_S = 900


def relay_limit(argv):
    if argv[:1] == ["version"] and any(a in ("release", "rehearse") for a in argv[1:]):
        return RELAY_LONG_S
    return RELAY_S


# What a relayed verb prints comes back whole up to this, so a record printed
# as JSON or YAML (aerie bug all --format json) still parses; past it the
# start is cut, and said on stderr, since a cut document read as a whole one
# is worse than a refusal.
OUT_MAX = 16 * 1024 * 1024
ERR_MAX = 20000


def _cut(out, err):
    out, err = out or "", err or ""
    if len(out) > OUT_MAX:
        err = (f"{product.said} the output was {len(out)} characters: only the last {OUT_MAX} are here\n" + err)
        out = out[-OUT_MAX:]
    return {"out": out, "err": err[-ERR_MAX:]}
