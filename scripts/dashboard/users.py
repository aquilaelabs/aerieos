"""Who may sign in to the DASHBOARD, and what they are allowed to see.

Not signin.py, which is the flow for signing in to Claude. Adjacent names,
unrelated jobs: that one hands a code to `claude auth login`, this one decides
whether the person at the browser gets a page at all.

The design is docs/users.md; this is step 1 of roadmap #22 and deliberately
enforces nothing. It replaces one string comparison (`DASHBOARD_AUTH`) with a
store of accounts, so that a later step has somebody to ask about. Every
account created here is an owner or an admin, and both can do everything, which
is why a single-operator install notices no difference at all.

Three roles: `owner` (exactly one, undeletable), `admin` (everything but acting
on the owner) and `user` (named projects, and the work inside them). The role
and the project list are stored now and read now; they are ENFORCED in step 2.

Passwords are pbkdf2-hmac-sha256 from the standard library, because the
dashboard has no dependencies and is not acquiring one for this. The iteration
count lives in each record rather than in a constant here, so raising it later
upgrades people as they sign in instead of locking everybody out at once.
"""
import base64
import hashlib
import hmac
import json
import os
import re
import secrets
import sys
import threading
import time
from pathlib import Path

# The request-field reader verb() shares with the server (fields.py), found
# beside this file however it was loaded: the login path and bb load it by
# path, where a plain sibling import finds nothing.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from fields import field  # noqa: E402
import roles  # noqa: E402
import refusals

STATE = Path("/config")
write_json = None
# prefs.for_user: one person's settings on one project, for the git
# identity override below. Injected, so users.py stays the module the
# login path imports on its own.
project_prefs = None
import sealtext  # noqa: E402
import statefile  # noqa: E402
# Against the other processes that write the accounts too (aerie users), not
# this one's threads alone.
_lock = statefile.FileLock(lambda: _file())

ROLES = ("owner", "admin", "user")
# 600k is the OWASP floor for pbkdf2-sha256 at the time of writing. It costs
# about a fifth of a second here, which is the right price for a login and the
# wrong one for anything on a poll. Nothing calls this per request.
ITERATIONS = 600_000
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._@+-]{0,63}$")


def configure(*, state, write_json, project_prefs=None, nodes_of=None):
    globals().update(STATE=Path(state), write_json=write_json,
                     project_prefs=project_prefs)
    if nodes_of is not None:
        globals()["nodes_of"] = nodes_of


# nodes_of(u): the nodes of the projects an account is on, which is what a
# node grant's scope "mine" means. Set by the server from prefs.
nodes_of = None


def _file():
    return STATE / "users.json"


# --- passwords -------------------------------------------------------------

def hash_password(password, iterations=ITERATIONS):
    salt = secrets.token_bytes(16)
    dk = hashlib.pbkdf2_hmac("sha256", password.encode(), salt, iterations)
    return f"pbkdf2_sha256${iterations}${salt.hex()}${dk.hex()}"


def check_password(stored, password):
    """Constant-time where it counts, and False on anything malformed.

    A record this cannot parse is a record nobody can sign in as, which is the
    safe direction: a corrupted file locks the dashboard rather than opening
    it, and `aerie users passwd` is the way back.
    """
    try:
        kind, iters, salt, want = str(stored).split("$", 3)
        if kind != "pbkdf2_sha256":
            return False
        dk = hashlib.pbkdf2_hmac("sha256", password.encode(),
                                 bytes.fromhex(salt), int(iters))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(dk.hex(), want)


# --- the store -------------------------------------------------------------

def mint_uid():
    """A stable id for an account, minted once and never reused.

    The NAME is not it. The owner is deliberately renameable, which is the
    only way to retire the seeded one since it cannot be deleted, and every
    other account can be renamed too, so anything durable hung off a name is
    orphaned the first time somebody uses that. Homes, tab layouts, themes and
    the Claude-session holder all hang off this instead. Same rule as a node's
    (docs/nodes.md §15, door 1): ids are minted, never derived, never reused.
    """
    return "u_" + secrets.token_hex(4)


def load():
    # Read once while the file is the same file (statefile.read_json):
    # a status read asked for it seventy times. Its own copy each.
    d = statefile.read_json(_file())
    if not isinstance(d, dict) or not isinstance(d.get("users"), dict):
        return {"users": {}}
    return d


def unreadable():
    """Why the accounts file is there and cannot be read, or "".

    `load` answers no accounts for a file that is missing, which is a fresh
    install, and for one that is cut short or not JSON, which is not: read
    as no accounts, the first-owner page opened to whoever reached the port,
    and making that owner wrote over the accounts a person could still have
    mended. So the two are told apart here, and everything that asks "is
    there no account yet" asks this as well."""
    f = _file()
    try:
        if not f.exists():
            return ""
        d = json.loads(f.read_text())
    except (OSError, ValueError) as e:
        return f"{f.name} cannot be read ({str(e)[:120]})"
    if not isinstance(d, dict) or not isinstance(d.get("users"), dict):
        return f"{f.name} is not an accounts file"
    return ""


def fresh():
    """Whether nobody has made an account here yet: no accounts, and not an
    accounts file that cannot be read."""
    return not load()["users"] and not unreadable()


def _save(d):
    # Never over an accounts file that cannot be read: what is in it
    # is somebody's accounts, and this would be the empty view of them.
    why = unreadable()
    if why:
        raise OSError(f"{why}: not written over; mend it or put back a copy from /config/backups first")
    # Private from the instant it is in place, where the helper can take a
    # mode (statefile's); the harness and aerie users hand in one that cannot.
    try:
        write_json(_file(), d, mode=0o600)
    except TypeError:
        write_json(_file(), d)
    # The file holds password hashes. write_json does not know that, so the
    # mode is set here rather than assumed, and tolerated when it fails,
    # because a dashboard that will not start is worse than one whose file is
    # readable by an account that could read /config anyway.
    try:
        os.chmod(_file(), 0o600)
    except OSError:
        pass


def grants_stamp():
    """A short text that moves when what any account may see moves: each
    account's role, its roles of your own and its spaces. Never with a
    sign-in, which writes the same store (an account's `seen`): whatever
    keeps an answer for an account while its rights stand asks this, not the
    file's time."""
    rows = sorted((str(u.get("uid", "")), str(u.get("role", "user")), sorted(map(str, u.get("roles") or [])),
                   sorted(map(str, u.get("projects") or [])))
                  for u in load()["users"].values() if isinstance(u, dict))
    return hashlib.sha256(json.dumps(rows).encode()).hexdigest()[:16]


def all_users():
    """Every account, without the hashes. What a listing is allowed to see."""
    out = []
    for name, u in sorted(load()["users"].items()):
        pr = u.get("prefs") if isinstance(u.get("prefs"), dict) else {}
        out.append({"name": name, "uid": u.get("uid", ""),
                    "role": u.get("role", "user"),
                    "projects": list(u.get("projects") or []),
                    # The roles it carries: its role, and any of your own.
                    "roles": roles.roles_of(u),
                    "created": u.get("created", 0), "seen": u.get("seen", 0),
                    # The Profile fields, for the Users tab's edit dialog:
                    # never a credential, never the theme.
                    "profile": {k: str(pr.get(k) or "")[:n] for k, n in PROFILE_FIELDS.items()}})
    return out


def get(name):
    u = load()["users"].get(str(name))
    return {**u, "name": str(name)} if u else None


def uid_of(u):
    """The minted id for a principal, or "" for the server's own contexts
    (ALL), which are nobody: a background sweep has no tab strip, and every
    per-account store treats "" as "do not store".

    A session answers "" too: it is a caller of its own kind
    and carries no account's id, so whatever keeps something by this id keeps
    nothing for a session unless its handler asked whose by name. It
    answered its person's id until then, and each handler that was a
    person's alone had to remember to refuse a session as well.
    """
    if (u or {}).get("session"):
        return ""
    uid = (u or {}).get("uid") or ""
    return "" if uid == "\u0000server" else str(uid)


def seat_of(u):
    """The id of the person a session works for, "" for anything that is not
    a session or was minted for nobody: whose terminal it is. Asked by name
    where a session's route acts for that person (their memories and
    conversations on the space, their git token, what a hook files as
    theirs) and nowhere else."""
    u = u or {}
    return str(u.get("seat") or "") if u.get("session") else ""


def whose(u):
    """The person a caller is, or works for: an account's own id, a
    session's seat. For the routes a session's table names, where the work
    is the person's whoever's hands did it."""
    return uid_of(u) or seat_of(u)


def tmux_prefix(u):
    """What this account's shell sessions are named with, or "" for none.

    A SHELL is per account: two people opening a terminal on one project must
    not land in each other's, which is what one name would do, since tmux
    attaches to an existing session rather than making a second.

    The OWNER is the exception, and it is the same exception as the home
    (lib/common.sh's user_home): they keep the unprefixed names, because a box
    with one operator is every box until somebody adds a second account, and
    an upgrade that renamed every running session under them would be a cost
    paid by everyone to serve a case most installs never reach.

    A Claude session is never prefixed at all, whoever opens it: one
    conversation per project is the rule, and who holds it is a record the
    dashboard keeps rather than a name (roadmap #26 step 2).
    """
    uid = whose(u)
    return f"{uid}~" if uid and uid != owner_uid() else ""


def owner_uid():
    for u in load()["users"].values():
        if u.get("role") == "owner":
            return u.get("uid") or ""
    return ""


def prefs(u):
    """This account's own settings: the theme, today. Never secret, and
    carried in the state payload, so nothing here may hold a credential."""
    rec = get((u or {}).get("name") or "") or {}
    p = rec.get("prefs")
    return dict(p) if isinstance(p, dict) else {}


# What an account may say about itself on its Profile tab, and how long
# each may be. Whitelisted by name: the store is read on the login path and
# holds password hashes, so nothing arbitrary is parked in it.
PROFILE_FIELDS = {"full_name": 120, "email": 200, "git_name": 120, "git_email": 200}


def account_of(u):
    """The account behind a principal: itself, or for a session's token the
    account it was minted for, found by uid. A session has an author too,
    and it is the person's."""
    u = u or {}
    if u.get("session") and u.get("seat"):
        for name, rec in load()["users"].items():
            if isinstance(rec, dict) and rec.get("uid") == u["seat"]:
                return {**rec, "name": name}
    return u


def profile(u):
    """The account's own settings, for its Profile page: never a credential."""
    p = prefs(account_of(u))
    return {k: str(p.get(k) or "")[:n] for k, n in PROFILE_FIELDS.items()}


def git_identity(u, project=""):
    """The name and email this account's commits carry: its git identity
    where it set one, else its real name and email, else nothing, because a
    made-up address would be a lie in every log it landed in (git_ready).

    Per ACCOUNT, not per project: two people working on one project are
    two authors, and a repo-level user.name would make them one. It reaches
    a session as git's environment (bb-tty exports GIT_AUTHOR_* and
    GIT_COMMITTER_*), which outranks any config a repository carries, so a
    project set up under the old per-project identity commits as the person
    at the keyboard all the same.
    """
    p = profile(u)
    # A per-project override first where the person set one: somebody may
    # commit to one repository under a different address, and that is a choice
    # about their own commits rather than the project's about everybody's.
    # Each field falls back on its own, so an override may set the email and
    # leave the name alone.
    base = {"name": p["git_name"] or p["full_name"],
            "email": p["git_email"] or p["email"]}
    over = {}
    if project and project_prefs:
        acc = account_of(u)
        over = project_prefs(str(acc.get("uid") or ""), project) or {}
    return identity_over(base, over)


def identity_over(base, over):
    """`base` with a per-project override applied, field by field.

    Beside git_identity so the precedence is written once: project_list wants
    the answer for a dozen projects from one read of each file, so it resolves
    them through here rather than calling git_identity per row.
    """
    over = over or {}
    return {"name": str(over.get("git_name") or "") or base["name"],
            "email": str(over.get("git_email") or "") or base["email"]}


def git_ready(u, project=""):
    """Whether this account's commits would carry an author: a name and an
    email, from the git fields or the plain ones. A Claude session is not
    started without it: every project is a repository, and a commit with
    no author is one git refuses, halfway through whatever the session was
    doing. Nothing is invented to fill the gap: an address made up from an
    account name would be a lie in every log it lands in."""
    g = git_identity(u, project)
    return bool(g["name"] and g["email"])


def git_env(u, project=""):
    """The four variables git reads ahead of any config, for a subprocess
    committing on this account's behalf; {} for a principal that is nobody."""
    g = git_identity(u, project)
    if not (g["name"] and g["email"]):
        return {}
    return {"GIT_AUTHOR_NAME": g["name"], "GIT_AUTHOR_EMAIL": g["email"],
            "GIT_COMMITTER_NAME": g["name"], "GIT_COMMITTER_EMAIL": g["email"]}


def profile_set(name, patch):
    """Merge the Profile page's fields: PROFILE_FIELDS only, each capped."""
    keep = {}
    for k, n in PROFILE_FIELDS.items():
        if k in patch:
            keep[k] = " ".join(str(patch.get(k) or "").split())[:n]
    if not keep:
        return {"error": "nothing here is a profile field"}
    for k in ("email", "git_email"):
        if keep.get(k) and not EMAIL_RE.fullmatch(keep[k]):
            return {"error": f"{keep[k]} is not an email address"}
    return prefs_set(name, keep)


# One local part, one @, a host with a dot in it, no whitespace. Not the
# RFC, whose grammar admits addresses no mail server has seen, but the
# shape every address anybody types here has, and the one a typo breaks.
EMAIL_RE = re.compile(r"[^\s@]+@[^\s@]+\.[^\s@]+")


def change_password(name, current, new):
    """An account changing its OWN password: the current one is checked
    first, so a browser left signed in is not enough to lock its owner out."""
    if not authenticate(name, current or ""):
        return {"error": "the current password is not right"}
    return set_password(name, new)


def prefs_set(name, patch):
    """Merge into an account's prefs. Keys are whitelisted by the caller:
    this is reached from a signed-in browser, so an unbounded dict here would
    be a place to park arbitrary data in a file the login path reads."""
    with _lock:
        d = load()
        u = d["users"].get(str(name))
        if not u:
            return {"error": f"no account called {name}"}
        cur = u.get("prefs")
        u["prefs"] = (dict(cur) if isinstance(cur, dict) else {}) | dict(patch)
        _save(d)
    return {"ok": True, "prefs": u["prefs"]}


def owner_name():
    for name, u in load()["users"].items():
        if u.get("role") == "owner":
            return name
    return ""


# --- signing in ------------------------------------------------------------

# A hash nobody's password matches, checked for a name that has no account,
# so a wrong name costs what a wrong password does and the time taken does
# not say which names are accounts.
_NOBODY = "pbkdf2_sha256$600000$" + "00" * 16 + "$" + "00" * 32


def authenticate(name, password, where=""):
    """The account, or None. The only place a password is checked. `where`
    (the address asking, a node's id and the address it names) is what
    wrong passwords are counted against: past PW_HOLD_AFTER in a quarter of
    an hour from one place, every door says no without looking until the
    oldest ages out, and each wrong one past PW_SLOW_AFTER for one account
    waits a little longer."""
    if where and pw_held(where):
        return None
    u = get(name)
    if not check_password(u.get("password", "") if u else _NOBODY, password or "") or not u:
        if where:
            time.sleep(pw_missed(name, where))
        return None
    return u


# Wrong passwords counted: sign-in page, Basic, an app's sign-in,
# a node's file door. An address is held, an account only slowed, so
# nobody can lock its owner out by guessing at it.
PW_WINDOW = 900
PW_SLOW_AFTER = 5
PW_HOLD_AFTER = 100
_pw_misses = {}
_pw_lock = threading.Lock()


def _pw_recent(key, now, add=False):
    ts = [t for t in _pw_misses.get(key, []) if now - t < PW_WINDOW]
    if add:
        ts = (ts + [now])[-PW_HOLD_AFTER:]
    if ts:
        _pw_misses[key] = ts
    else:
        _pw_misses.pop(key, None)
    return ts


def counted_address(sock, forwarded="", trusted=()):
    """The address a wrong password is counted against. The socket's own,
    which a client cannot write, unless the socket is a proxy this install
    trusts (its own tunnel, a proxy named in Settings): then the address
    that proxy says it passes on, the last one in X-Forwarded-For that is
    not itself a trusted proxy. Counted by the socket alone, everybody
    behind the tunnel or a reverse proxy was one address, and a hundred
    wrong passwords from anyone there held every one of them.
    `trusted` is addresses and networks as text; what does not read as one
    is ignored, and a header from anybody else is ignored whole."""
    import ipaddress

    def addr(s):
        try:
            a = ipaddress.ip_address(str(s).strip().strip("[]"))
        except ValueError:
            return None
        return a.ipv4_mapped or a if a.version == 6 else a
    nets = []
    for t in trusted or ():
        try:
            nets.append(ipaddress.ip_network(str(t).strip(), strict=False))
        except ValueError:
            continue

    def is_proxy(a):
        return any(a.version == n.version and a in n for n in nets)
    here = addr(sock)
    if here is None:
        return str(sock or "")[:45]
    if is_proxy(here):
        for part in reversed(str(forwarded or "").split(",")):
            a = addr(part)
            if a is None:
                break                     # not an address: nothing past it is believed
            if not is_proxy(a):
                return str(a)
    return str(here)


def pw_held(where):
    """Seconds left before `where` is asked for a password again, or 0."""
    now = time.time()
    with _pw_lock:
        ts = _pw_recent(f"at:{where}", now)
    return int(PW_WINDOW - (now - ts[0])) + 1 if len(ts) >= PW_HOLD_AFTER else 0


def pw_missed(name, where):
    """A wrong password counted against the account and the place; the
    seconds to wait before answering it."""
    now = time.time()
    with _pw_lock:
        if len(_pw_misses) > 10000:
            for k in list(_pw_misses):
                _pw_recent(k, now)
        _pw_recent(f"at:{where}", now, add=True)
        n = len(_pw_recent(f"name:{str(name or '').lower()[:64]}", now, add=True))
    return min(5.0, 0.5 * (n - PW_SLOW_AFTER + 1)) if n >= PW_SLOW_AFTER else 0.0


# Basic auth arrives on EVERY request `aerie` makes and on every request the test
# suite makes, and a pbkdf2 verify costs a fifth of a second BY DESIGN. So the
# answer is remembered for a minute: the price stays on the sign-in rather than
# on the poll. What is kept is a digest of the credential and never the
# credential, and the account's stamp with it, so changing a password drops
# the cached answer on the next request instead of a minute later.
_recent = {}
_RECENT_S = 60


def authenticate_pair(pair, where=""):
    """`user:password` as Basic auth and `aerie` send it.

    Split on the FIRST colon: a password may contain one, a username may not.
    """
    name, sep, password = str(pair or "").partition(":")
    if not sep:
        return None
    key = hashlib.sha256(str(pair).encode()).hexdigest()
    now = time.monotonic()
    with _lock:
        hit = _recent.get(key)
    if hit and hit[1] > now:
        u = get(hit[0])
        if u and hmac.compare_digest(stamp(u), hit[2]):
            return u
    u = authenticate(name, password, where=where)
    if u:
        with _lock:
            if len(_recent) > 64:            # a bounded cache, not a leak
                _recent.clear()
            _recent[key] = (u["name"], now + _RECENT_S, stamp(u))
    return u


def touch(name):
    """Record that this account was just used. Best effort: a failed write
    here must never cost somebody their sign-in."""
    try:
        with _lock:
            d = load()
            if name in d["users"]:
                d["users"][name]["seen"] = int(time.time())
                _save(d)
    except (OSError, ValueError):
        pass


def stamp(u):
    """What a session cookie is bound to, besides the name.

    The hash itself, folded down. Changing a password or deleting an account
    changes it, so every cookie issued against the old one stops verifying,
    which is how a stateless token gets revocation without a table to keep.
    """
    return hashlib.sha256(str((u or {}).get("password", "")).encode()).hexdigest()[:16]


# --- who may see and do what ------------------------------------------------
#
# Enforced from step 2. The shape to hold to: a project somebody cannot see is
# ABSENT rather than refused, which server.project_list() does by filtering,
# and that makes the existence check and the permission check the same check.
# Asking about a project you were not given returns what a typo returns.

# The server's own non-request contexts: a boot log, a background sweep, the
# doctor. They are not a person and are not filtered, and they say so by
# passing this rather than by passing None, which would be indistinguishable
# from "nobody is signed in" and must not be.
ALL = {"role": "owner", "projects": ["*"], "name": "\u0000server",
       "uid": "\u0000server"}
# repos.key_of, handed over by the server: the project a name stands
# for, a repository's being its project's. An account's project list and its
# project roles are kept by project, so every name is asked through it.
# Unset, every name is its own.
home_of = None


def key_of(name):
    """The project `name` stands for (repos.key_of), or `name`."""
    return home_of(name) if home_of else name

# What a `user` may not do to a project they DO have. Named, not derived: a
# verb that should be restricted and is not listed is a decision somebody has
# to make, not something to infer from a URL.
#
# There is no "delete" here because there is no delete: a project is removed
# by moving it to the trash and purging it, and both are `trash`.
USER_DENIES = ("rename", "trash", "node", "create", "terminal", "terminal-any", "git-auth", "runner",
               "docker-write", "docker-any", "toolchains-write", "jobs", "lock", "command-pin", "version", "debug",
               "ftp")


def sees_all(u):
    """Whether every project is LISTED for this account.

    Owner and admin see everything, and this is deliberately not the same
    question as whether they may touch it (see may_work). An administrator
    hidden from a project could not administer it, and a list with holes in it
    is how somebody goes looking for a project that is right there.

    A record carrying "*" sees everything too, which is what the seeded owner
    gets.
    """
    if u is ALL:
        return True
    if not u:
        return False                        # not signed in sees nothing
    return u.get("role") in ("owner", "admin") or "*" in (u.get("projects") or [])


def may_work(u, name):
    """Whether this account may CHANGE anything about `name`.

    The project list means the same thing for every role, which is the whole
    point of it: a project you did not take on is one you cannot edit, start a
    Claude session in, or rebuild, for an administrator exactly as for a
    user. What differs is the remedy. An administrator can add any project to
    their own list and carry on; a user has to be given one.

    So this is not a security boundary for an administrator and is not sold as
    one: it is the seatbelt that stops somebody with rights over forty
    projects working on the wrong one. For a `user` it is a boundary, because
    they cannot grant themselves anything.
    """
    if u is ALL:
        return True
    if not u:
        return False
    # A session works on the one project its token was minted for. The
    # others in its list are the ones that project reads (prefs.reads),
    # there to be seen and never changed.
    if u.get("session"):
        return name == u["session"] or key_of(name) == key_of(u["session"])
    # "*" lists every project (sees_all) and takes none on: the
    # owner works on what they added to their own list, like everybody,
    # as a safeguard against working on the wrong one by accident.
    # A repository is worked on by whoever is on its project.
    return key_of(name) in _keys(u)


def _keys(u):
    """The projects an account's list names, each as its project's key: an
    entry written as a repository's name before that repository was put in
    a project (an import, a clone) counts for the project it is in now."""
    return {key_of(p) for p in ((u or {}).get("projects") or [])}


def visible(u, names):
    """`names`, minus what this account may not see."""
    if sees_all(u):
        return list(names)
    allow = _keys(u)
    return [n for n in names if key_of(n) in allow]


def may_see(u, name):
    return sees_all(u) or key_of(name) in _keys(u)


def is_owner(u):
    """Whether the account behind this caller is AerieOS's owner: for a
    session, the account its token stands for (account_of), never what the
    session's own record says of itself."""
    return (account_of(u) or {}).get("role") == "owner"


def is_admin(u):
    """Whether this account owns the machinery: nodes, toolchains, settings,
    other accounts. Everything that is not a project.

    A session token is never one, whatever it says: session_principal builds
    it with `user`, and this refuses to be talked out of that even if a future
    caller hands in a record claiming otherwise."""
    if (u or {}).get("session"):
        return False
    return u is ALL or (u or {}).get("role") in ("owner", "admin")


def may_node(u, action, node_id=""):
    """Whether this account may do `action` on the node `node_id`, for the
    capabilities scoped over nodes (toolchains-write, jobs,
    node, terminal). "" when it may, else the reason, like may."""
    if u is ALL:
        return ""
    if not u:
        return "not signed in"
    # No node named, for a node's area, is every node (the controller's own
    # where a verb takes none): a role held on named nodes alone is on none
    # of them (it was answered as "anywhere", so a
    # role on one node installed on the controller), as may_instance says.
    if not node_id and roles.CAP_AREA.get(action, ("", ""))[0] in roles.NODE_AREAS:
        return may_instance(u, action, "")
    if roles.granted(u, action, node=str(node_id or "") or None, nodes_of=nodes_of):
        return ""
    # A node area's answer is the node's: asking again with no node
    # would answer "anywhere" for a role held on other nodes.
    area = roles.CAP_AREA.get(action, ("", ""))[0]
    if area in roles.NODE_AREAS and node_id:
        return may(u, action) or "your roles do not give that on this node"
    return may(u, action) or "that is not one of your roles' grants on that node"


def may_instance(u, action, instance="", name=""):
    """Whether this account may do `action` on one instance of its area (a
    node, a runner's NODE_ID/SLOT: roles.INSTANCE_AREAS), "" when it
    may, else the reason. No `instance` is a new one, which a role holding
    the area on named instances alone does not reach: it is on none of them
    yet. `name` is how the refusal names the instance."""
    if u is ALL:
        return ""
    if (why := may(u, action)):
        return why
    area, need = roles.CAP_AREA.get(action, ("projects", "write"))
    if area not in roles.INSTANCE_AREAS or is_admin(u) or (u or {}).get("session"):
        return ""
    label = next((a[1] for a in roles.AREAS if a[0] == area), area)
    lvl, what = ("Write" if need == "write" else "Read"), {"runner": "runner", "clusters": "cluster"}.get(area, "node")
    if not instance:
        if roles.nodes_for(u, area, need) is None:
            return ""
        return (f"your roles give {label} {lvl} on some {what}s, not on every one, "
                f"and a new {what} is none of them yet: a role holding it on every {what} is set on the Roles page")
    if roles.granted(u, action, node=instance if area in roles.NODE_AREAS else None, instance=instance):
        return ""
    return f"your roles give no {label} {lvl} on {name or instance}: an administrator gives one on the Users page"


# What a session may ask for at all, each still bounded by the account
# behind it (_session_account_why) and by its space's dials where the route
# reads them: reading its space and the ones it reads, working in it, and
# the relayed verbs. Everything else is a person's, said by name above
# where there are words for it and in one sentence where there are not.
SESSION_MAY = ("read", "work", "write", "bb")

# The actions a session is refused whoever its account is, with what each
# reaches, for the refusal.
PERSON_ONLY = {
    "controller": "the controller's settings, logs and checks",
    "controller-read": "the controller's logs",
    "nodes-write": "changing the nodes",
    "containers-read": "every space's containers",
    "settings": "a space's settings, sessions and snapshots",
    "signing": "a space's signing keys",
}


def may(u, action, project=None):
    """Whether this account may do `action`, optionally to `project`.

    Returns "" when it may, and the reason when it may not, so a caller says
    the reason rather than inventing one, and a refusal reads the same
    wherever it is made.
    """
    if u is ALL:
        return ""
    if not u:
        return "not signed in"
    # Ahead of the admin pass, because it applies to them too: a project you
    # have not taken on is read-only whoever you are. The remedy differs and
    # the sentence says so.
    if project is not None and not may_see(u, project):
        return refusals.NO_SPACE              # the same answer a typo gets
    # A session on a project that reads this one: every read goes through,
    # and every write is refused with the reason, which is the whole of
    # what "reads" means. `aerie` is the relay, whose own door keeps the
    # relayed words to reads (bbrelay.admit).
    if project is not None and u.get("session") and project != u["session"] \
            and project in (u.get("reads") or []):
        if action in READ_ACTIONS:
            return _session_account_why(u, "read", project)
        return (f"{project} is read-only from a session on {u['session']}: it reads "
                f"{project}'s code and notebook, and a session on {project} is what changes them")
    if project is not None and not may_work(u, project):
        # Read-only, and so read: an administrator sees every space, and one
        # not taken on still reads its notebook and code (the seatbelt
        # stops changes, not reading).
        if action in READ_ACTIONS and is_admin(u):
            return ""
        return ("you hold no role on this space: give yourself one on it in your "
                "settings on the Users page" if is_admin(u) else
                "you were not given this space")
    # A session may never write the house rules it is being held to. Ahead of
    # the admin pass, because the operator's OWN session carries a token with
    # the operator's uid on it. This is not a question about who somebody is
    # but about what a session is, which is the same reason is_admin refuses
    # to be talked out of `user` above.
    if action == "rules" and (u or {}).get("session"):
        return ("a session cannot change the rules it is being held to: they "
                "are the operator's, written on the space's Overview in the notebook")
    # ...nor hand out the project's files to people outside AerieOS.
    if action == "ftp" and (u or {}).get("session"):
        return "who may reach a space's files over FTP is a person's to set, not a session's"
    # ...and may not approve what it has waiting (roadmap #27): a session
    # signing off its own additions is the setting not existing.
    if action == "pending" and (u or {}).get("session"):
        return ("what a session has waiting is the operator's to approve or "
                "deny, on the notebook; a session cannot answer for itself")
    # ...nor reach what was the administrator's before the areas said who
    # may: the controller, its settings and logs, the nodes,
    # every container, a project's settings, sessions and snapshots, and
    # its signing keys. A role reaches them for a person; a session's token
    # carries its account's uid, and is still a session.
    if action in PERSON_ONLY and (u or {}).get("session"):
        return f"{PERSON_ONLY[action]} is a person's, not a session's"
    # The grants: what the account's roles allow, on this project
    # where one is named. The built-in roles reproduce the answers from
    # before roles existed; a role of your own says exactly what it grants.
    if roles.granted(u, action, project, may_work):
        return ""
    if action in USER_DENIES:
        # What the action is and why it is guarded, with what it needs named:
        # the area and level a role gives, not "an
        # administrator's", since a role of anybody's may grant it.
        what, why = {
            "rename": ("renaming a space", ""),
            "trash": ("deleting a space", ""),
            "lock": ("locking a space", "it ends whoever's session is running there"),
            "command-pin": ("moving the pinned commands", "they are one set for everybody on this controller"),
            "version": ("moving a space's version, releasing it or changing who may",
                        "a release pushes a tag with the space's own credentials"),
            "jobs": ("running a command on a node", "a job runs outside every session's view, as the "
                     "node's own account, so it reaches everything on that machine"),
            "node": ("choosing which node a space builds on",
                     "a node is shared, so changing it reaches every space on it"),
            # The CI runner tab:
            # its status stays on the Tools card for everybody.
            "runner": ("the CI runner's settings", "its status is on the Tools card"),
            # A project this account made would not be in the list it was
            # given, so it would vanish on the next paint, and the create
            # dialog is one of the two places a git token is written.
            "create": ("making a space", "the spaces you can work on are the ones you were given"),
            # The one that makes the rest of the role mean something.
            # Everything else here is enforced by this server, in Python,
            # and a shell is the way around all of it: one uid, one tmux
            # server, and Bash covered by no deny list. Without a terminal
            # there is no hole to argue about, which is why an account
            # that may not have one gets a Claude console instead of a
            # window it could point somewhere else (roadmap #27).
            "terminal": ("a shell", "your agent's session opens as a console instead"),
            "terminal-any": ("a shell", "one on no space reaches every space's trees"),
            "git-auth": ("how a space authenticates to its remote", "the token is what pushes, and "
                         "changing the method or clearing it reaches everybody who works on it"),
            "docker-write": ("starting and stopping containers", "you can see what is running and open it"),
            "docker-any": ("changing a container of no space", "it is nobody's to answer for but the whole controller's"),
            "toolchains-write": ("installing on a node", "these are gigabytes on shared disk"),
            "debug": ("reading a machine's logs and the controller's diagnostics", ""),
            "ftp": ("setting up file access over FTP", "it hands the space's files to a server on the network"),
        }[action]
        return f"{what} {_needs(action, project)}" + (f" ({why})" if why else "")
    if action == "admin":
        return f"that {_needs(action, None)}"
    # Everything else, for a person, is what their roles give and nothing
    # more (no role, no permission); it used to
    # be allowed to anybody on the project's list. A session keeps its own
    # project's work: its token carries no roles, and the project's Claude
    # may settings are what hold it.
    if not (u or {}).get("session"):
        return _roles_why(action, project)
    # A session's own short list: what one may ask for at all,
    # each then held to the account behind it. It used to be everything the
    # lines above did not name, so an action added tomorrow was a session's
    # until somebody remembered it was not.
    if action not in SESSION_MAY:
        return f"that is a person's to do, not a session's ({action}): a session works on its own space, through aerie"
    return _session_account_why(u, action, project if project is not None else u.get("session"))


def _needs(action, project=None):
    """What an action needs, as a refusal says it: "needs
    Projects Write on alpha, which your roles do not give: an administrator
    gives it on the Users page"."""
    area, need = roles.CAP_AREA.get(action, ("projects", "write"))
    label = next((a[1] for a in roles.AREAS if a[0] == area), area)
    where = f" on {project}" if project else " Everywhere" if action in roles.EVERYWHERE_ONLY else ""
    return (f"needs {label} {'Write' if need == 'write' else 'Read'}{where}, which your roles do not give: "
            "an administrator gives it on the Users page")


def _roles_why(action, project=None, whose="your"):
    """The refusal for an action no role gives, naming the area and level."""
    area, need = roles.CAP_AREA.get(action, ("projects", "write"))
    label = next((a[1] for a in roles.AREAS if a[0] == area), area)
    where = f" on {project}" if project else " Everywhere" if action in roles.EVERYWHERE_ONLY else ""
    return f"{whose} roles give no {label} {'Write' if need == 'write' else 'Read'}{where}: an administrator gives one on the Users page"


def _session_account_why(u, action, project):
    """A session does no more than the account behind it:
    what its own rules allow, and what that account's roles
    give on the project, whichever is less. "" when the account may."""
    acct = account_of(u)
    if not acct or acct is u or not acct.get("name"):
        return ""
    if is_admin(acct) or roles.granted(acct, action, project, may_work):
        return ""
    return _roles_why(action, project, f"{acct['name']}'s") + "; a session does no more than its account"


# --- what a session gets instead of the operator's password --------------
#
# A Claude session used to inherit DASHBOARD_AUTH, which is how "only the
# operator may install a toolchain" ended up being a rule the code asked nicely
# about (bug #16). It gets one of these instead: one project, `user` rights,
# and an expiry. Whoever holds it can do what a user can do on that project
# and nothing else: no other project, no nodes, no toolchains, no accounts.
#
# Stateless, signed with a key kept in the store. That buys revocation without
# a table to keep: rotating the key invalidates every session token at once,
# which is the granularity that matters here: they are minted fresh on every
# connection, so there is nothing long-lived to revoke individually.
# The prefix is the token's version. What follows it is base64 of fields
# joined by `|`, the space first, and that much is read outside this file:
# the command a session runs on a node takes the space from its token to
# know where to keep a renewed one (lib/bbapi.py keep_token), and that
# command is the bundle the node holds, which may be an older build's. So
# under this prefix fields are only ever added after the ones there are,
# before the signature, and a token laid out any other way takes a prefix
# of its own, which every reader of this one refuses as no token of theirs.
SESSION_PREFIX = "bbs_"
SESSION_TTL = 12 * 3600


def _session_key():
    with _lock:
        d = load()
        k = d.get("session_key")
        if not k:
            k = secrets.token_hex(32)
            d["session_key"] = k
            _save(d)
    return k.encode()


def revoke_sessions():
    """Rotate the key: every token minted before this stops verifying."""
    with _lock:
        d = load()
        d["session_key"] = secrets.token_hex(32)
        _save(d)
    return {"ok": True}


# How long a session's token can be renewed from the moment its first one was
# minted: past this the session is opened again, so a token that leaked while
# in use does not live for as long as somebody keeps using it.
SESSION_MAX_AGE = 30 * 24 * 3600


def stamp_of(uid):
    """The stamp of the account with this id (what its cookies and its
    key-store window are bound to), or "" for none."""
    u = next((rec for rec in load()["users"].values() if isinstance(rec, dict) and rec.get("uid") == uid), None) if uid else None
    return stamp(u) if u else ""


def _session_mark(uid):
    """What a token minted for an account is bound to, besides its key: the
    account's stamp, folded down. A password change moves it, so every token
    that account's sessions hold stops verifying with the browsers' cookies;
    "" for no account, and for one that is gone."""
    if not uid:
        return ""
    u = next((rec for rec in load()["users"].values() if isinstance(rec, dict) and rec.get("uid") == uid), None)
    return hashlib.sha256(("session|" + stamp(u)).encode()).hexdigest()[:8] if u else ""


def cut_session_tokens(pairs):
    """Every token minted so far for each (project, uid) of `pairs` stops
    verifying: what ending an account's last session on a space does to the
    token that session held, which a copy of it would otherwise outlive by
    its remaining hours and renew for a month. A token minted after this
    moment for the same pair is a new session's and holds. Old cuts are
    dropped once no token from before them could still be renewed."""
    now = int(time.time())
    with _lock:
        d = load()
        cuts = d.get("session_cuts") if isinstance(d.get("session_cuts"), dict) else {}
        cuts = {k: v for k, v in cuts.items() if isinstance(v, int) and now - v < SESSION_MAX_AGE + SESSION_TTL}
        for project, uid in pairs:
            if project and uid:
                cuts[f"{uid}|{project}"] = now
        d["session_cuts"] = cuts
        _save(d)
    return {"ok": True}


def _session_cut(project, uid):
    """When the pair's tokens were last cut, or 0."""
    cuts = load().get("session_cuts")
    at = cuts.get(f"{uid}|{project}") if isinstance(cuts, dict) and uid else 0
    return at if isinstance(at, int) else 0


def mint_session(project, ttl=SESSION_TTL, uid="", born=None):
    """A token for one project and, when it is for a terminal on a node,
    for one ACCOUNT: `uid` names whose session it is, which is what lets
    the node fetch that account's sign-in and nobody else's. A token
    minted with no account can do what a session on the project can do and
    nothing personal.

    It carries when its session's first token was minted (`born`, kept
    across renewals), how long it lasts, and the account's mark: the three
    a renewal and a revocation are decided from.
    """
    now = int(time.time())
    exp = str(now + int(ttl))
    # A first token is born after any cut of its pair, the second a session
    # ended and the next began included.
    born = int(born) if born else max(now, _session_cut(project, uid) + 1)
    more = f"{born:x}.{int(ttl):x}.{_session_mark(uid)}"
    body = f"{project}|{exp}|{uid}|{more}"
    sig = hmac.new(_session_key(), body.encode(), hashlib.sha256).hexdigest()[:32]
    return SESSION_PREFIX + base64.urlsafe_b64encode(
        f"{body}|{sig}".encode()).decode().rstrip("=")


def _session_read(tok):
    """What a session token says, once it verifies: {project, exp, uid, born,
    ttl}, or None for one that is not a token, has run out, was signed with
    another key, or was minted for an account that is gone or has changed
    its password since.

    A token from before it carried its own lifetime has four parts: it is
    read as one born when it ends less twelve hours, bound to no mark, and
    its renewal is of today's shape.
    """
    tok = str(tok or "")
    if not tok.startswith(SESSION_PREFIX):
        return None
    raw = tok[len(SESSION_PREFIX):]
    try:
        body = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode()
        parts = body.split("|")
        if len(parts) not in (4, 5):
            return None
        project, exp, uid = parts[:3]
        more, sig = (parts[3], parts[4]) if len(parts) == 5 else (None, parts[3])
    except (ValueError, UnicodeDecodeError):
        return None
    if not exp.isdigit() or int(exp) < time.time():
        return None
    signed = "|".join(parts[:-1])
    want = hmac.new(_session_key(), signed.encode(), hashlib.sha256).hexdigest()[:32]
    if not hmac.compare_digest(sig, want):
        return None
    born, ttl = int(exp) - SESSION_TTL, SESSION_TTL
    if more is not None:
        try:
            born_x, ttl_x, mark = more.split(".")
            born, ttl = int(born_x, 16), int(ttl_x, 16)
        except ValueError:
            return None
        # The account's mark as it is now: another password, or no such
        # account, and the token is no token.
        if uid and not hmac.compare_digest(mark, _session_mark(uid) or "\0"):
            return None
    # Its session was ended (the account's last on the space): the token it
    # held is no token, whoever holds a copy.
    if uid and born <= _session_cut(project, uid):
        return None
    # A token minted for an account that is gone is no token (a removed
    # account's session went on working, and renewing, held to nothing but
    # its space's dials). One minted for nobody is the controller's own
    # (aerie users token on it, the harness), and stays so.
    if uid and not any(isinstance(rec, dict) and rec.get("uid") == uid for rec in load()["users"].values()):
        return None
    return {"project": project, "exp": int(exp), "uid": uid, "born": born, "ttl": max(1, ttl)}


def renewal(tok):
    """A fresh token for the same session, when this one is past half its
    life, or "" when it is not (or is not a session token at all).

    A token lasts twelve hours and a conversation does not: one that was
    minted when its tab was opened ran out overnight while the session was
    still working, and every aerie verb stopped with "expired" until the tab
    was opened again. From the remote view there is no tab to open, so the
    operator ended the session. So every authenticated call from a session
    is an opportunity to renew: past the halfway mark the answer carries a
    new token for the same project and the same account, and aerie writes it
    where it looks. A session in use does not run out; one idle for its
    token's whole life does, and that one is told what to do.

    The new token is the old one's in everything but its end: the same
    account (it once came back minted for nobody, which no account's roles
    held and no account's removal ended), and the same lifetime, so a
    half-hour token renews for half an hour and never for twelve. A month
    from the session's first token it is renewed no more (SESSION_MAX_AGE).

    Only a token that still VERIFIES is renewed. An expired one is not, which
    is what makes its lifetime mean something for a token that leaked.
    """
    p = _session_read(tok)
    if not p:
        return ""
    now = time.time()
    if p["exp"] - now > p["ttl"] / 2 or now - p["born"] > SESSION_MAX_AGE:
        return ""
    return mint_session(p["project"], ttl=p["ttl"], uid=p["uid"], born=p["born"])


# What a session may do to a project it reads: look, and relay the reading
# verbs (checked word by word in bbrelay.admit). Everything else is a write.
READ_ACTIONS = ("read", "bb")


def with_reads(u, reads):
    """The session principal widened to the projects its own reads: they
    join its list, so the visibility gates let them through, and `reads`
    says which they are, so the write gates refuse them by name."""
    if not u or not u.get("session"):
        return u
    reads = [r for r in (reads or []) if r and r != u["session"]]
    return {**u, "projects": list(dict.fromkeys([u["session"], key_of(u["session"]), *reads])), "reads": reads}


def session_principal(tok):
    """The account a session token stands for, or None.

    Not a stored account: a synthetic principal with `user` rights over the
    one project it was minted for. `session` marks it as one, so an audit row
    can say a session did this rather than naming a person who did not, and
    `seat` is the account it was minted for, when it was minted for one.
    """
    p = _session_read(tok)
    if not p:
        return None
    project, uid = p["project"], p["uid"]
    # A caller of its own kind: no role's rights and no
    # account's id. `seat` names the person it works for, which the routes a
    # session's table names ask for by name (seat_of, whose).
    return {"name": f"session:{project}", "kind": "session", "role": "session",
            "projects": list(dict.fromkeys([project, key_of(project)])), "session": project, "seat": uid}


# --- editing ---------------------------------------------------------------

def claim(name, password):
    """Make the owner, on a store that has none. The first-run screen's verb.

    Not `add`, which refuses the owner role on purpose: there is only ever
    one, and it is not somebody an administrator creates. This is the one path
    that makes it, and it is closed by its own result: the second call finds
    an account and refuses.
    """
    name = str(name or "").strip()
    if not NAME_RE.match(name):
        return {"error": "a name is letters, digits and . _ @ + - , up to 64"}
    if len(password or "") < 8:
        return {"error": "a password is at least 8 characters"}
    with _lock:
        if unreadable():
            return {"error": f"the accounts file is there and cannot be read ({unreadable()}): "
                             "no first account is made over it"}
        d = load()
        if d["users"]:
            return {"error": "this container already has an account"}
        d["users"][name] = {"uid": mint_uid(), "role": "owner",
                            # Sees every project by role; takes each on
                            # like everybody.
                            "projects": [],
                            "password": hash_password(password),
                            "created": int(time.time()), "seen": 0,
                            "prefs": {}}
        moved = _smb_follow(d["users"][name], password)
        _save(d)
    if moved:
        _smb_tell()
    return {"ok": True, "name": name}


def add(name, password, role="user", projects=None):
    name = str(name or "").strip()
    if not NAME_RE.match(name):
        return {"error": "a name is letters, digits and . _ @ + - , up to 64"}
    if role not in ROLES or role == "owner":
        return {"error": "role must be admin or user: there is only one owner"}
    if len(password or "") < 8:
        return {"error": "a password is at least 8 characters"}
    with _lock:
        d = load()
        if name in d["users"]:
            return {"error": f"{name} already has an account"}
        d["users"][name] = {"uid": mint_uid(), "role": role,
                            # No role, so no permission, until one is given on
                            # the Roles tab (admin is its own).
                            "roles": [],
                            "projects": list(projects or []),
                            "password": hash_password(password),
                            "created": int(time.time()), "seen": 0,
                            "prefs": {}}
        moved = _smb_follow(d["users"][name], password)
        _save(d)
    if moved:
        _smb_tell()
    # Its own key made now, as every account's is at the start.
    import accountkeys
    if accountkeys.STATE is not None:
        accountkeys.key_of((d["users"].get(name) or {}).get("uid") or "")
    return {"ok": True, "name": name}


def adopt(owner, people):
    """A prepared configuration's accounts (firstboot.py), on a
    store with nobody in it: the owner from a name and a password hash in
    this file's own scheme (a stick maker hashed what was typed), and each
    person by name and role with no password, which the owner sets on the
    Users page, and their SMB password's NT hash where one came with them.
    {ok, made: [names], skipped: [(name, why)]} or {error}."""
    name = str((owner or {}).get("name") or "").strip()
    pw = str((owner or {}).get("password_hash") or "")
    if not NAME_RE.match(name):
        return {"error": "the owner's name is letters, digits and . _ @ + - , up to 64"}
    if not re.fullmatch(r"pbkdf2_sha256\$\d+\$[0-9a-f]{32}\$[0-9a-f]{64}", pw):
        return {"error": "the owner's password is not a hash this controller reads"}
    made, skipped = [], []
    with _lock:
        d = load()
        if d["users"]:
            return {"error": "this controller already has an account"}
        now = int(time.time())
        d["users"][name] = {"uid": mint_uid(), "role": "owner", "projects": [], "password": pw,
                            "created": now, "seen": 0, "prefs": {}}
        made.append(name)
        _people_into(d, people, now, made, skipped)
        _save(d)
    _keys_for(made)
    return {"ok": True, "made": made, "skipped": skipped}


def adopt_people(people):
    """A prepared configuration's people made once the first-run page has
    made the owner, where the stick came with no owner's password:
    each by name and role with no password, and their SMB password's NT
    hash where one came with them. {ok, made, skipped} or {error}."""
    made, skipped = [], []
    with _lock:
        d = load()
        if not d["users"]:
            return {"error": "no owner yet"}
        _people_into(d, people, int(time.time()), made, skipped)
        _save(d)
    _keys_for(made)
    return {"ok": True, "made": made, "skipped": skipped}


def _people_into(d, people, now, made, skipped):
    """Each of `people` made in `d` as adopt makes them, a name taken or not
    a name set apart with why."""
    for p in people or []:
        pn = str((p or {}).get("name") or "").strip()
        role = str((p or {}).get("role") or "user")
        nt = str((p or {}).get("smb_nt") or "").upper()
        if not NAME_RE.match(pn) or pn in d["users"]:
            skipped.append((pn, "not a name, or a name taken"))
            continue
        if role not in ("admin", "user"):
            role = "user"
        u = {"uid": mint_uid(), "role": role, "roles": [], "projects": [], "password": "",
             "created": now, "seen": 0, "prefs": {}}
        if re.fullmatch(r"[0-9A-F]{32}", nt):
            u["smb_nt"], u["smb_at"] = _nt_kept(nt), now
        d["users"][pn] = u
        made.append(pn)


def _keys_for(made):
    import accountkeys
    if accountkeys.STATE is not None:
        for n in made:
            accountkeys.key_of((load()["users"].get(n) or {}).get("uid") or "")


def accounts_in_use():
    """The accounts a person has made or used: any with a password or that
    has signed in. One a stick's first boot made from the old system's share
    users (adopt: no password, never seen) is not, so a controller carrying
    only those is still a fresh one a move may land on."""
    return sum(1 for u in load()["users"].values()
               if isinstance(u, dict) and (u.get("password") or int(u.get("seen") or 0) > 0))


# ---- SMB passwords ----
# A share on the controller's own machine is reached as the account's own
# Unix user there (bbu- and the id's hex, accounts.py), by the account's name
# and password: a share lists people, and has no password of its own.
# Samba wants the NT hash (MD4 of the password in
# UTF-16LE), which is what is kept here and handed to the own machine's
# agent in its hello; the password itself is never stored. The hash opens
# the shares as the password does and is far weaker than the password's own
# hash, so it is kept for as few accounts as need it:
# on a machine that serves shares, for an account a share names, made from
# the password as that account next signs in or changes it, and taken away
# when no share names it any more; it was made for every account at every
# sign-in, in the users file and every copy of it. A person may set one
# apart on Profile (smb_follows is absent then), which is theirs until they
# clear it. It is in the users file and nowhere else, and never listed.

# () -> the Unix users a share this install serves names (its users and its
# readers), or None while that is not known (the own machine has not said):
# set by server.py to nodes.smb_named.
share_named = None


def _named():
    """Those Unix users, or None where nobody can say."""
    try:
        got = share_named() if share_named else None
    except Exception:                                          # noqa: BLE001 (a question, never the sign-in's fault)
        return None
    return None if got is None else set(got)

def _md4(data):
    """MD4 (RFC 1320): the system's own where it still offers it, else the
    one written out here, since OpenSSL 3 keeps it from hashlib by default
    and the cryptography library has none. It is what Samba's NT hash is,
    kept for no other use."""
    try:
        return hashlib.new("md4", data, usedforsecurity=False).digest()
    except (ValueError, TypeError):
        pass
    return _md4_here(data)


def _md4_here(data):
    """MD4 written out, for a machine whose OpenSSL does not offer it."""
    mask = 0xFFFFFFFF
    f = lambda x, y, z: (x & y) | (~x & z)  # noqa: E731
    g = lambda x, y, z: (x & y) | (x & z) | (y & z)  # noqa: E731
    h = lambda x, y, z: x ^ y ^ z  # noqa: E731
    rot = lambda x, n: ((x << n) | (x >> (32 - n))) & mask  # noqa: E731
    msg = bytearray(data) + b"\x80"
    msg += b"\x00" * ((56 - len(msg) % 64) % 64) + (len(data) * 8).to_bytes(8, "little")
    a, b, c, d = 0x67452301, 0xEFCDAB89, 0x98BADCFE, 0x10325476
    for off in range(0, len(msg), 64):
        x = [int.from_bytes(msg[off + i:off + i + 4], "little") for i in range(0, 64, 4)]
        aa, bb, cc, dd = a, b, c, d
        for i in range(16):
            k, sh = i, (3, 7, 11, 19)[i % 4]
            a, d, c, b = d, c, b, rot((a + f(b, c, d) + x[k]) & mask, sh)
        for i in range(16):
            k, sh = (i % 4) * 4 + i // 4, (3, 5, 9, 13)[i % 4]
            a, d, c, b = d, c, b, rot((a + g(b, c, d) + x[k] + 0x5A827999) & mask, sh)
        for i in range(16):
            k, sh = (0, 8, 4, 12, 2, 10, 6, 14, 1, 9, 5, 13, 3, 11, 7, 15)[i], (3, 9, 11, 15)[i % 4]
            a, d, c, b = d, c, b, rot((a + h(b, c, d) + x[k] + 0x6ED9EBA1) & mask, sh)
        a, b, c, d = (a + aa) & mask, (b + bb) & mask, (c + cc) & mask, (d + dd) & mask
    return b"".join(v.to_bytes(4, "little") for v in (a, b, c, d))


def nt_hash(password):
    """The NT hash Samba keeps for a password, as 32 upper-case hex digits."""
    return _md4(str(password).encode("utf-16-le")).hex().upper()


def _serves_shares():
    """Only a controller on its own machine serves shares, so only there is the
    NT hash, weaker than the password's own, kept at all."""
    return os.environ.get("AERIE_INSTALL", "") == "bare-metal"


def _smb_follow(u, password, named=False):
    """The account's share password follows its sign-in, where one was not
    set apart and a share names the account; with no share naming it, a hash
    that followed is taken away and none is made. Where it is not known who
    is named, one that is there is kept in step and none is made. Called
    with the store's lock held and the password in hand; whether the record
    changed."""
    if not _serves_shares() or (u.get("smb_nt") and not u.get("smb_follows")):
        return False
    named = _named() if named is False else named
    if named is not None and smb_user_of(u.get("uid") or "") not in named:
        return _smb_drop(u)
    if named is None and not u.get("smb_nt"):
        return False
    nt = nt_hash(password)
    if smb_nt_of(u) == nt and u.get("smb_follows"):
        return False
    u["smb_nt"], u["smb_at"], u["smb_follows"] = _nt_kept(nt), int(time.time()), True
    return True


def _smb_drop(u):
    """A hash that followed the password, taken off the record; whether one was there."""
    if not (u.get("smb_follows") and u.get("smb_nt")):
        return False
    for k in ("smb_nt", "smb_at", "smb_follows"):
        u.pop(k, None)
    return True


def smb_take_up(name, password):
    """A person signing in: the share password made from the one they just
    proved where a share names them and they have none (they were named
    since they last signed in, or came by a move), and one that followed
    taken away where no share names them any more."""
    if not _serves_shares():
        return
    with _lock:
        d = load()
        u = d["users"].get(str(name))
        if not (u and _smb_follow(u, password)):
            return
        _save(d)
    _smb_tell()


# An account's share password is kept as Samba keeps it, the NT hash, which
# stands for the password on every share: whoever reads it signs in to them
# without knowing the password. So it is sealed at rest under the install
# key where there is one (seal, unseal and sealing are the server's to
# hand over), and opened only to be compared and to be handed to the
# machine that serves the shares. A process with no install key at hand
# (the command's own) writes one open, and the next start seals it.
seal = None
unseal = None
sealing = None


# () -> None: the machine that serves the shares asked to say hello now, so
# a share password made, changed or taken away reaches its Samba on the next
# poll rather than the next ten-minute hello (the server's to hand over).
smb_moved = None


def _smb_tell():
    """A share password moved: the machine serving the shares told at once."""
    if smb_moved:
        smb_moved()


def _nt_kept(nt):
    """An NT hash as an account's record keeps it: sealed where there is an install key."""
    if nt and seal and sealing and sealing():
        return sealtext.wrap(seal(str(nt).encode()))
    return str(nt)


def smb_nt_of(u):
    """The account's NT hash, opened, or "" where it has none or it is
    sealed and does not open here."""
    v = str((u or {}).get("smb_nt") or "")
    if not sealtext.is_sealed(v):
        return v
    try:
        return unseal(sealtext.unwrap(v)).decode() if unseal else ""
    except Exception:                                       # noqa: BLE001 (Locked, or damaged: no hash)
        return ""


def smb_kept():
    """Every account with a share password, for the Keys page: [{name, sealed}]."""
    return [{"name": name, "sealed": sealtext.is_sealed(str(u.get("smb_nt")))}
            for name, u in sorted(load()["users"].items()) if u.get("smb_nt")]


def smb_seal_all(again=False):
    """Seal every share password's hash kept open, at a start with an
    install key, and `again` the ones sealed already (a key's change, or a
    migration's ask). One that does not open is left as it is. How many."""
    if not (seal and sealing and sealing()):
        return 0
    n = 0
    with _lock:
        d = load()
        for u in d["users"].values():
            v = str(u.get("smb_nt") or "")
            if not v or (sealtext.is_sealed(v) and not again):
                continue
            nt = smb_nt_of(u)
            if nt:
                u["smb_nt"] = _nt_kept(nt)
                n += 1
        if n:
            _save(d)
    return n


def smb_prune():
    """Every share password that followed its account's sign-in, on an
    account no share names any more, taken away; how many. Nothing where it
    is not known who is named."""
    named = _named()
    if named is None:
        return 0
    with _lock:
        d = load()
        gone = sum(1 for u in d["users"].values()
                   if smb_user_of(u.get("uid") or "") not in named and _smb_drop(u))
        if gone:
            _save(d)
    if gone:
        _smb_tell()
    return gone


def smb_user_of(uid):
    """The Unix user an account is on a node (accounts.py's user_of)."""
    return "bbu-" + uid[2:] if re.fullmatch(r"u_[0-9a-f]{8}", str(uid or "")) else ""


def set_smb_password(name, password):
    """Set (8 characters at least) or, with "", clear the account's SMB
    password: {ok} or {error}. The own machine's agent takes it up at its
    next poll, asked to say hello (_smb_tell)."""
    if password and len(password) < 8:
        return {"error": "an SMB password is at least 8 characters"}
    with _lock:
        d = load()
        u = d["users"].get(name)
        if not u:
            return {"error": f"no account called {name}"}
        u.pop("smb_follows", None)
        if password:
            u["smb_nt"], u["smb_at"] = _nt_kept(nt_hash(password)), int(time.time())
        else:
            u.pop("smb_nt", None); u.pop("smb_at", None)
        _save(d)
    _smb_tell()
    return {"ok": True, "name": name, "set": bool(password)}


def smb_users():
    """Every account with an SMB password: [{user, nt, name}] for the own
    machine's hello, the Unix user, the hash and the name it signs in by.
    One that followed the sign-in of an account no share names any more is
    taken away first (smb_prune), so the machine is never handed it."""
    if any(u.get("smb_follows") and u.get("smb_nt") for u in load()["users"].values()):
        smb_prune()
    out = []
    for _name, u in sorted(load()["users"].items()):
        user = smb_user_of(u.get("uid") or "")
        # Opened for the machine that serves the shares; one that does not
        # open here is not handed on as its seal.
        if user and (nt := smb_nt_of(u)):
            out.append({"user": user, "nt": nt, "name": str(_name)})
    return out


def smb_names():
    """{unix user: account name} for every account, so a share's users
    read as people on the page."""
    return {smb_user_of(u.get("uid") or ""): name for name, u in load()["users"].items() if smb_user_of(u.get("uid") or "")}


def smb_resolve(names):
    """A share's users as the page sends them (an account's name, role:NAME
    for everybody holding a role, or a Unix user the machine has) to the
    Unix users Samba is told: (users, "") or ([], why)."""
    d = load()["users"]
    out = []
    for raw in names:
        n = str(raw or "").strip()
        if not n:
            continue
        if n.startswith("role:"):
            role, hit = n[5:], False
            for _name, u in sorted(d.items()):
                if role in roles.roles_of(u) and smb_user_of(u.get("uid") or ""):
                    out.append(smb_user_of(u["uid"])); hit = True
            if not hit:
                return [], f"nobody holds the role {role}"
        elif n in d and smb_user_of(d[n].get("uid") or ""):
            out.append(smb_user_of(d[n]["uid"]))
        elif re.fullmatch(r"[a-z_][a-z0-9_-]{0,31}", n):
            out.append(n)
        else:
            return [], f"{n} is not an account, a role (role:NAME) or a user name"
    return list(dict.fromkeys(out)), ""


def set_password(name, password):
    if len(password or "") < 8:
        return {"error": "a password is at least 8 characters"}
    with _lock:
        d = load()
        if name not in d["users"]:
            return {"error": f"no account called {name}"}
        d["users"][name]["password"] = hash_password(password)
        # When, for what was signed in under the old one and holds no
        # cookie to stop verifying: a phone's device token (devices.py).
        d["users"][name]["password_at"] = int(time.time())
        moved = _smb_follow(d["users"][name], password)
        uid = d["users"][name].get("uid") or ""
        _save(d)
    if moved:
        _smb_tell()
    # Every browser's cookie stops verifying with the stamp; the sign-ins
    # they named go too, so the tokens they kept in use are not.
    _signed_out_everywhere(uid)
    return {"ok": True, "name": name}


def _signed_out_everywhere(uid):
    try:
        import logins                                       # noqa: PLC0415
        if logins.STATE is not None and uid:
            logins.drop_all(uid)
    except ImportError:
        pass
    # ...and the key store shut with them: a window picked for eight
    # hours went on handing out the person's tokens after a password change
    # meant to stop exactly that.
    try:
        import unlocks                                      # noqa: PLC0415
        if uid:
            unlocks.lock(uid, why="signed out everywhere")
    except ImportError:
        pass


def set_role(name, role):
    """Change a role, never to or from owner.

    The owner is the account every other rule is a guard rail around: it cannot
    be demoted, and nobody can be promoted into a second one. Renaming it is
    `rename`; that is the one thing about it that moves.
    """
    if role not in ROLES or role == "owner":
        return {"error": "role must be admin or user"}
    with _lock:
        d = load()
        u = d["users"].get(name)
        if not u:
            return {"error": f"no account called {name}"}
        if u.get("role") == "owner":
            return {"error": "the owner cannot be demoted"}
        u["role"] = role
        _save(d)
    return {"ok": True, "name": name, "role": role}


def set_projects(name, projects):
    with _lock:
        d = load()
        u = d["users"].get(name)
        if not u:
            return {"error": f"no account called {name}"}
        # By project: a repository named stands for its project.
        u["projects"] = list(dict.fromkeys(p if p == "*" else key_of(str(p)[:120]) for p in (projects or [])))[:200]
        _save(d)
    return {"ok": True, "name": name, "projects": u["projects"]}


def give_owner_role(project, new_uid, old_uid=""):
    """PROJECT_owner moves with the project: off the account that
    owned it, onto the one that does, on that project alone."""
    project = key_of(project)
    name = roles.ensure_owner_role(project)
    with _lock:
        d = load()
        for u in d["users"].values():
            pr = u.get("project_roles") if isinstance(u.get("project_roles"), dict) else {}
            have = [r for r in pr.get(project) or [] if r != name]
            if u.get("uid") == new_uid:
                have.append(name)
                u.setdefault("projects", [])
                if project not in u["projects"]:
                    u["projects"].append(project)
            if have:
                pr[project] = have
            else:
                pr.pop(project, None)
            u["project_roles"] = pr
        _save(d)
    return name


def give_project_role(project, uid, role):
    """Add one role on one project to an account, which puts it on the
    project: an invitation accepted."""
    with _lock:
        d = load()
        for u in d["users"].values():
            if u.get("uid") != uid:
                continue
            project = key_of(project)
            pr = u.get("project_roles") if isinstance(u.get("project_roles"), dict) else {}
            pr[project] = sorted(set((pr.get(project) or []) + [str(role)]))
            u["project_roles"] = pr
            u.setdefault("projects", [])
            if project not in u["projects"] and "*" not in u["projects"]:
                u["projects"].append(project)
        _save(d)


def take_on(name, project):
    """Put one project on this account's own list, the way the Users page
    does; nothing to do for an account that has it or has every project.
    What the create paths call for whoever made the project:
    an administrator's new project was otherwise one they had not
    taken on, read-only to them until they added it by hand."""
    with _lock:
        d = load()
        u = d["users"].get(name)
        if not u:
            return {"error": f"no account called {name}"}
        have = list(u.get("projects") or [])
        project = key_of(str(project)[:120])
        if project in have:
            return {"ok": True, "name": name, "projects": have}
        u["projects"] = (have + [project])[:200]
        _save(d)
    return {"ok": True, "name": name, "projects": u["projects"]}


def rename(name, new):
    new = str(new or "").strip()
    if not NAME_RE.match(new):
        return {"error": "a name is letters, digits and . _ @ + - , up to 64"}
    with _lock:
        d = load()
        if name not in d["users"]:
            return {"error": f"no account called {name}"}
        if new in d["users"]:
            return {"error": f"{new} already has an account"}
        d["users"][new] = d["users"].pop(name)
        _save(d)
    return {"ok": True, "name": new, "was": name}


def remove(name):
    with _lock:
        d = load()
        u = d["users"].get(name)
        if not u:
            return {"error": f"no account called {name}"}
        if u.get("role") == "owner":
            return {"error": "the owner cannot be deleted: rename it instead"}
        d["users"].pop(name)
        _save(d)
    # Its invitations go, and what it owned falls back to AerieOS's owner.
    import membership
    membership.forget_account(u.get("uid") or "")
    # ...and its key store: its own key, what it linked, and the
    # projects linked to it, each then saying so.
    import accountkeys
    import gitcreds
    if accountkeys.STATE is not None:
        accountkeys.forget(u.get("uid") or "")
    if gitcreds.STATE is not None and u.get("uid"):
        gitcreds.unlink_account(u["uid"], name)
    _signed_out_everywhere(u.get("uid") or "")
    return {"ok": True, "name": name}


# ---------------------------------------------------------------------------
# the Users tab's verbs, one call from the dashboard's /api/users

def own_prefs(name, want):
    """An account setting its OWN appearance, which is nobody else's
    business: the theme, and the welcome panel's two marks. (payload,
    status)."""
    if not isinstance(want, dict):
        return {"error": "prefs is an object"}, 400
    # Named, not merged wholesale. This file is read on the login path
    # and holds password hashes; an unbounded dict here would be a
    # place to park arbitrary data in it.
    keep = {}
    theme = str(want.get("theme") or "")
    if re.fullmatch(r"[a-z]{2,12}", theme):
        keep["theme"] = theme
    # Dark, light or the device's own: the scheme's other half, kept
    # beside it for the same reason.
    if want.get("mode") in ("dark", "light", "system"):
        keep["mode"] = want["mode"]
    # Less motion, or what the device asks for: a
    # person's own, kept beside the scheme for the same reason.
    if want.get("motion") in ("reduce", "system"):
        keep["motion"] = want["motion"]
    # The welcome panel's two marks: the getting-started guide has
    # been read, and which image's changelog was acknowledged.
    if isinstance(want.get("welcome_seen"), bool):
        keep["welcome_seen"] = want["welcome_seen"]
    if isinstance(want.get("image_seen"), str) and re.fullmatch(r"[0-9a-f]{0,40}", want["image_seen"]):
        keep["image_seen"] = want["image_seen"]
    # The tour: which pages this account has toured, by their kind,
    # and whether it skips the tour on every page; both cleared by Show the
    # tours again.
    if isinstance(want.get("tour_seen"), list):
        keep["tour_seen"] = sorted({str(k) for k in want["tour_seen"][:64] if re.fullmatch(r"[a-z][a-z0-9-]{0,30}", str(k))})
    if isinstance(want.get("tour_off"), bool):
        keep["tour_off"] = want["tour_off"]
    # A person's time zone: their quiet windows and their
    # dates. "" is none, the controller's clock; anything else a zone this
    # machine knows, said when it is not.
    if "tz" in want:
        tz = str(want.get("tz") or "")
        if tz and not zone_ok(tz):
            return {"error": f"not a time zone this machine knows: {tz[:64]}"}, 400
        keep["tz"] = tz
    # A terminal's look, this person's in every tab of AerieOS's own
    # terminal: its text size, cursor and colors. Named and
    # bounded, as everything here is.
    if isinstance(want.get("term"), dict):
        import prefs as project_prefs
        t, look = want["term"], {}
        if isinstance(t.get("size"), int) and 9 <= t["size"] <= 28:
            look["size"] = t["size"]
        if t.get("cursor") in ("block", "bar", "underline"):
            look["cursor"] = t["cursor"]
        if isinstance(t.get("blink"), bool):
            look["blink"] = t["blink"]
        if t.get("scheme") in project_prefs.TERM_SCHEMES:
            look["scheme"] = t["scheme"]
        # ...and each scheme's colors as this person changed them:
        # by scheme, each a terminal color's name and a
        # #rrggbb, so a project given that scheme wears them too, and Reset
        # is taking one scheme's away.
        if isinstance(t.get("colors"), dict):
            cols = {}
            for sch, got in t["colors"].items():
                if sch in project_prefs.TERM_SCHEMES and isinstance(got, dict):
                    one = {k: v.lower() for k, v in got.items()
                           if k in TERM_COLORS and isinstance(v, str) and re.fullmatch(r"#[0-9a-fA-F]{6}", v)}
                    if one:
                        cols[sch] = one
            look["colors"] = cols
        keep["term"] = look
    if not keep:
        return {"error": "nothing here is a setting"}, 400
    return prefs_set(name, keep), 200


def zone_ok(tz):
    """Whether `tz` names a time zone this machine knows, by its IANA name."""
    if not re.fullmatch(r"[A-Za-z][A-Za-z0-9_+-]*(?:/[A-Za-z0-9_+-]+){0,2}", tz or "") or len(tz) > 64:
        return False
    try:
        from zoneinfo import ZoneInfo
        ZoneInfo(tz)
        return True
    except (KeyError, ValueError, OSError, ImportError):     # ZoneInfoNotFoundError is a KeyError
        return False


# The colors a terminal's scheme is made of, as xterm.js names them: its
# ground, text, cursor and selection, and the sixteen ANSI colors.
TERM_COLORS = ("background", "foreground", "cursor", "selectionBackground",
               "black", "red", "green", "yellow", "blue", "magenta", "cyan", "white",
               "brightBlack", "brightRed", "brightGreen", "brightYellow",
               "brightBlue", "brightMagenta", "brightCyan", "brightWhite")


def _members_refused(name, want, may_change):
    """Why this change to `name`'s projects may not be made, or "": each
    project added or taken off is asked of may_change (membership's rule:
    an invite-only project's people are its owner's to change)."""
    if not may_change:
        return ""
    have = {p if p == "*" else key_of(p) for p in (get(name) or {}).get("projects") or []}
    for p in sorted(have ^ {p if p == "*" else key_of(str(p)) for p in want}):
        if p == "*":
            continue
        why = may_change(p)
        if why:
            return why
    return ""


def _verb_refused(act, req, me):
    """Why `me` may not do `act` to the account `req` names, or "": the
    owner's account is the owner's alone, and an administrator's account
    and the admin role an administrator's, held here as
    assign holds them (Accounts Write alone set a
    role to admin, its own among them, and an administrator reset the
    owner's password)."""
    if me is None or me is ALL:
        return ""
    target = get(field(req, "name")) or {}
    # Signing its devices out is a change to an account as much as a new
    # password is.
    changes = act in ("edit", "remove", "device-signout")
    if target.get("role") == "owner" and me.get("role") != "owner" and changes:
        return "the owner's account is the owner's alone to change"
    raising = field(req, "role") in ("admin", "owner") or "admin" in [str(r) for r in (req.get("roles") or [])
                                                                     if isinstance(req.get("roles"), list)]
    if not is_admin(me) and (raising or (target.get("role") == "admin" and changes)):
        return "the admin role and an administrator's account are an administrator's to change"
    if field(req, "role") == "owner":
        return "there is one owner, made at the first run"
    # ...and so is an account that holds more than the asker does, everywhere
    # or on one space: its password set, its name changed or the account
    # removed is that account taken, and with it every area its roles hold
    # (Accounts and roles Write alone set the password of an account with
    # Jobs and Controller Write and signed in as it, and of a space's owner
    # and had the space).
    if not is_admin(me) and changes and target:
        import membership
        who = target.get("name") or field(req, "name")
        past = sorted({a for r in roles.roles_of(target) for a in roles.beyond(me, r)})
        if past:
            return f"{who} holds {roles.areas_said(past)}, which you do not hold at that level: an administrator changes that account"
        for p, names in sorted((target.get("project_roles") or {}).items()):
            there = sorted({a for r in names for a in roles.beyond(me, r, project=p)})
            if there:
                return (f"{who} holds {roles.areas_said(there)} on {roles.shown(p)}, which you do not hold there at that level: "
                        "an administrator changes that account")
        if (had := membership.spaces_past(me, target)):
            return f"{who} is on {', '.join(had)}, which is not yours to give: an administrator changes that account"
    return ""


def role_refused(me, name):
    """Why `me` may not change the role `name` (write over it, remove it,
    set its two-factor rule), or "". An administrator may. Anybody else
    with Accounts and roles Write changes a role that holds nothing past
    what they hold themselves, and no built-in one: taking the second
    factor off the administrators' role, emptying a role or removing one
    off every account that held it asked nothing of who was asking."""
    if me is None or me is ALL or is_admin(me):
        return ""
    r = roles.all_roles().get(str(name or ""))
    if not r:
        return ""
    if str(name) in roles.BUILTIN:
        return f"{name} is built in, and an administrator's alone to change"
    past = roles.beyond(me, str(name))
    if past:
        return f"{roles.label(name)} holds {roles.areas_said(past)}, which you do not hold at that level: an administrator changes it"
    return ""


def verb(act, req, seen, may_change=None, me=None):
    """One of the Users page's verbs on an account, an administrator's (the
    server holds that gate): add, the account dialog's one Save (edit), and
    remove. The store's own functions above hold the owner's protections,
    and _verb_refused the ones that depend on who asks (`me`). `seen()` is
    the projects this administrator sees. {ok} or {error}."""
    name = field(req, "name")
    pw = req.get("password") or ""
    if (why := _verb_refused(act, req, me)):
        return {"error": why}
    if act == "edit" and "roles" in req:
        # This verb took a list of roles and set it with nothing asked of
        # who gave what: the one door past the rule that nobody gives what
        # they do not hold. Roles are given by assign, which holds it.
        return {"error": "an account's roles are given on the Roles page, not with its other details"}
    if act == "add":
        for p in req.get("projects") or []:
            why = may_change(p) if may_change else ""
            if why:
                return {"error": why}
        r = add(name, pw, role=field(req, "role") or "user",
                projects=req.get("projects") or [])
        # A name and an email with it, the Profile's own two fields
        # and nothing of the git identity, which is theirs to set.
        pr = req.get("profile") if isinstance(req.get("profile"), dict) else {}
        pr = {k: pr[k] for k in ("full_name", "email") if pr.get(k)}
        if not r.get("error") and pr:
            r2 = profile_set(name, pr)
            if r2.get("error"):
                r = r2
    elif act == "edit":
        # The Users page's dialog: everything about one account in one
        # Save. Each part is the store's own function, so the owner
        # protections hold here too; the rename goes last so every other
        # part lands under the name it was asked for. The projects are only
        # ones this administrator sees, by key or a repository's name that
        # stands for one, or the page becomes a way to learn what exists by
        # handing it out.
        r = {"ok": True, "name": name}
        if isinstance(req.get("profile"), dict) and req["profile"]:
            r = profile_set(name, req["profile"])
        if not r.get("error") and field(req, "role"):
            r = set_role(name, field(req, "role")) if (get(name) or {}).get("role") != field(req, "role") else r
        if not r.get("error") and isinstance(req.get("projects"), list):
            mine = {key_of(p) for p in seen()}
            want = [p for p in req["projects"] if key_of(str(p)) in mine]
            why = _members_refused(name, want, may_change)
            r = {"error": why} if why else set_projects(name, want)
        if not r.get("error") and pw:
            r = set_password(name, pw)
        if not r.get("error") and field(req, "to").strip() and field(req, "to").strip() != name:
            r = rename(name, field(req, "to").strip())
    elif act == "remove":
        r = remove(name)
    else:
        return {"error": "unknown action"}
    return r


def what_may(name):
    """What an account may do, said once: its roles by the
    names a person reads (and where each holds), and the areas they add up
    to with the best level held anywhere, in the Roles page's order."""
    rec = get(name) or {}
    # The projects that are projects now: a grant on one in the bin or
    # purged is kept, for a restore to bring back, and is not said, nor
    # counted toward what the account may do.
    import registry
    live = registry.is_project if registry.FILE is not None else (lambda _p: True)
    pr = {p: rs for p, rs in (rec.get("project_roles") or {}).items() if live(p)}
    rec = dict(rec, project_roles=pr)
    held = [roles.label(r) for r in roles.roles_of(rec) if r != "user"]
    for proj, names in sorted(pr.items()):
        own = roles.owner_role_name(proj)
        held += [f"{roles.label(r)} on {roles.shown(proj)}" for r in names if r != own]
        held += [roles.label(r) for r in names if r == own]
    got = roles.summary(rec)
    return {"roles": held,
            "may": [[label, "Write" if got[key] == "write" else "Read"]
                    for key, label, *_ in roles.AREAS if got.get(key)]}


def tab_view(me, projects, logins_of):
    """The Users page's read, an administrator's: every account with the
    Claude login each is bound to (logins_of, claudegrant's), the owner, who
    is asking, the roles, and the projects this administrator can hand
    out."""
    rows = logins_of(all_users())
    for r in rows:
        r["what_may"] = what_may(r.get("name"))
    return {"users": rows, "owner": owner_name(),
            "me": (me or {}).get("name", ""), "roles": list(ROLES),
            # The roles of your own, for the edit dialog's picker.
            "role_names": [n for n in roles.all_roles() if n not in roles.BUILTIN],
            # How each role is named to a person.
            "role_labels": {n: roles.label(n) for n in roles.all_roles()},
            "projects": projects}


# ---- an account's roles and projects, from the Roles tab -------------------

def assignable(me):
    """What `me` may change on the Roles page's top section: every project
    and Global roles for an administrator; for a project's owner who is
    not one, the projects they own, with roles on the user's projects only.
    {"admin": bool, "projects": [names]}."""
    import membership
    if not me or me.get("session"):
        return {"admin": False, "projects": []}
    # Accounts and roles Write through a role of one's own is the
    # administrator's top section too; assign keeps the built-in admin
    # itself an administrator's.
    if is_admin(me) or not may(me, "admin"):
        return {"admin": True, "projects": None}
    mine = uid_of(me)
    owned = sorted(p for p, r in membership._owners()["projects"].items()
                   if (r or {}).get("owner") == mine)
    return {"admin": False, "projects": owned}


def not_to_give(me, known, projects):
    """The roles `me` may not give, each with the areas it holds past
    theirs: {"roles": {name: areas}, "projects": {space: {name: areas}}},
    by the test assign holds a newly given role to. For the Roles page,
    which draws such a role's box dead with that on its row: the box was
    live, and the refusal came at Save. An administrator holds every area
    and is refused none."""
    out = {"roles": {}, "projects": {}}
    if not me or me.get("session") or is_admin(me):
        return out
    for n, r in (known or {}).items():
        r = r if isinstance(r, dict) else {}
        # The owner's is nobody's to give, and the plain account's holds nothing.
        if n in ("owner", "user"):
            continue
        if r.get("scope") == "global":
            if (past := roles.beyond(me, n)):
                out["roles"][n] = roles.areas_short(past)
            continue
        for p in projects or []:
            # A space's own owner role is given on that space alone.
            if r.get("project") in (None, "", p) and (past := roles.beyond(me, n, project=p)):
                out["projects"].setdefault(p, {})[n] = roles.areas_short(past)
    return out


def assign(me, name, global_roles=None, project_roles=None, may_join=None):
    """Set an account's Everywhere roles and the roles it holds on each
    project, as far as `me` may (assignable): what is outside that is kept
    as it was, never refused silently. The projects it is on follow the
    roles. `may_join(project)` says why the account may not join a
    space it is not on yet (membership's invite-only rule), as the Users
    page's edit asks it (a role given here put
    an account on an invite-only space). (payload, status)."""
    can = assignable(me)
    if not can["admin"] and not can["projects"]:
        return {"error": "the Roles page's people are an administrator's, or a space owner's for "
                         "their own spaces"}, 403
    # ...asked of the spaces this assignment changes alone: one outside what
    # `me` may assign is kept as it was below, never refused for.
    if may_join and isinstance(project_roles, dict):
        had = (get(name) or {}).get("project_roles") or {}
        for p, rs in project_roles.items():
            if not can["admin"] and str(p) not in set(can["projects"]):
                continue
            if isinstance(rs, list) and rs and not had.get(str(p)) and (why := may_join(str(p))):
                return {"error": why}, 403
    known = roles.all_roles()
    with _lock:
        d = load()
        u = d["users"].get(str(name or ""))
        if not u:
            return {"error": f"no account called {name}"}, 400
        # The owner's account is nobody's but the owner's to change.
        if u.get("role") == "owner" and (me or {}).get("role") != "owner":
            return {"error": "the owner's roles and spaces are the owner's alone"}, 403
        # ...and the built-in admin an administrator's, given or taken.
        if not is_admin(me) and (u.get("role") == "admin"
                                 or "admin" in [str(r) for r in global_roles or []]):
            return {"error": "the admin role and an administrator's account are an administrator's to change"}, 403
        if global_roles is not None:
            if not can["admin"]:
                return {"error": "Everywhere roles are an administrator's to give"}, 403
            want = [str(r) for r in global_roles if str(r) in known and str(r) != "owner"]
            # ...and nobody gives an Everywhere role that holds more than
            # they do: one newly given here is held to the giver's own areas.
            if not is_admin(me):
                had = {str(x) for x in (u.get("roles") or [])}
                for r in want:
                    if r not in had and (past := roles.beyond(me, r)):
                        return {"error": f"{roles.label(r)} holds {roles.areas_short(past)}, which you do not hold at that level: "
                                         "an administrator gives it"}, 403
            # Everywhere roles only: a role on a project is given on it.
            onp = [r for r in want if r not in roles.BUILTIN and known[r].get("scope") != "global"]
            if onp:
                return {"error": f"{', '.join(onp)} {'is a role' if len(onp) == 1 else 'are roles'} "
                                 "on a space: give it on the space, under Spaces"}, 400
            if "admin" in want:
                u["role"] = "admin"
            elif u.get("role") == "admin":
                u["role"] = "user"
            u["roles"] = sorted({r for r in want if r not in roles.BUILTIN})
        scope = None if can["admin"] else set(can["projects"])
        if project_roles is not None:
            pr = u.get("project_roles") if isinstance(u.get("project_roles"), dict) else {}
            for p, rs in (project_roles or {}).items():
                p = str(p)
                if scope is not None and p not in scope:
                    continue
                got = []
                for r in rs if isinstance(rs, list) else []:
                    role = known.get(str(r))
                    if not role:
                        continue
                    # A role on a project is given on it; an Everywhere
                    # one is the account's, above.
                    if role.get("scope") != "projects":
                        return {"error": f"{r} holds everywhere: give it under Everywhere roles"}, 400
                    # Nobody gives on a space what they do not hold there:
                    # one newly given is held to its giver's own areas on that
                    # space. Whoever held Accounts and roles Write gave any
                    # role on a space to an account already on it, their own
                    # among them, holding nothing there themselves.
                    if not is_admin(me) and str(r) not in (pr.get(p) or []) and (past := roles.beyond(me, str(r), project=p)):
                        return {"error": f"{roles.label(r)} holds {roles.areas_short(past)} on {roles.shown(p)}, which you do not hold there: "
                                         "the space's owner or an administrator gives it"}, 403
                    got.append(str(r))
                if got:
                    pr[p] = sorted(set(got))
                else:
                    pr.pop(p, None)
            u["project_roles"] = pr
            # On a project is holding a role there: the list follows
            # the roles, kept as it was where the account has every project.
            if "*" not in (u.get("projects") or []):
                u["projects"] = sorted(p for p, rs in pr.items() if rs)
        _save(d)
        out = {k: u.get(k) for k in ("role", "roles", "projects", "project_roles")}
    return {"ok": True, "name": name, **out}, 200


def rekey(old, new):
    """Every account's list and roles that name `old` (a repository, before
    it was put in a project) name its project `new` instead: what
    migration 0010 does, for a repository placed since (repos.place)."""
    with _lock:
        d = load()
        changed = False
        for u in d["users"].values():
            have = list(u.get("projects") or [])
            if old in have:
                u["projects"] = list(dict.fromkeys(new if p == old else p for p in have))
                changed = True
            pr = u.get("project_roles") if isinstance(u.get("project_roles"), dict) else {}
            if old in pr:
                was = pr.pop(old)
                pr[new] = sorted(set(pr.get(new) or []) | set(was if isinstance(was, list) else []))
                u["project_roles"] = pr
                changed = True
        if changed:
            _save(d)


def forget_project(project):
    """A project that is gone for good off every account: its list and the
    roles held on it (membership.forget_project)."""
    project = str(project or "")
    with _lock:
        d = load()
        changed = False
        for u in d["users"].values():
            have = list(u.get("projects") or [])
            if project in have:
                u["projects"] = [p for p in have if p != project]
                changed = True
            pr = u.get("project_roles") if isinstance(u.get("project_roles"), dict) else {}
            if project in pr:
                pr.pop(project)
                u["project_roles"] = pr
                changed = True
        if changed:
            _save(d)


def forget_role(name):
    """A removed role taken off every account that held it, everywhere and
    on each project: left on them, a role made later under the same
    name would hand them its access without anybody giving it. How many
    accounts held it."""
    n = 0
    with _lock:
        d = load()
        for u in d["users"].values():
            held = False
            if name in (u.get("roles") or []):
                u["roles"] = [r for r in u["roles"] if r != name]
                held = True
            pr = u.get("project_roles") if isinstance(u.get("project_roles"), dict) else {}
            for proj in list(pr):
                if name in (pr[proj] or []):
                    pr[proj] = [r for r in pr[proj] if r != name]
                    held = True
                    if not pr[proj]:
                        pr.pop(proj)
            if held:
                u["project_roles"] = pr
                n += 1
        if n:
            _save(d)
    return n
