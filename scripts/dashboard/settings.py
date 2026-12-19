"""Controller settings the operator changes on the Settings page.

The rule (env-only-what-must, on the Briefing tab): a setting is an
environment variable only when the container cannot start without it or the
host has to know it. Everything else lives here, in /config/settings.json,
edited on the Settings page and read by the boot hooks through bb_setting in
lib/common.sh: this file, else the default. Nothing reads an environment
variable for one of these any more (the rule `unreleased`).

Few keys, deliberately. The first pass moved fourteen variables here; the
operator then asked which of them needed to exist at all, and most did not:
the tab cap is a constant, the packages a node needs come from the package
manager and the controller carries what it needs in the image, the project
bootstrap and the icon name went with the features, and the commit identity
is a project's own (prefs.py, the settings dialog). Two more went with the
Claude Code install itself: this container does not carry it, so
whether to update it here and on which channel were settings about nothing:
a node installs its own and `claude update` in a session there keeps it
current.

A node's runner token and the address it registers with are not here
either: they go through mint-runner-token into a root-only store keyed by
node, because a session can write this file, and the organization a runner
token is minted for should not be a session's to change.
"""
import os
import re
import shutil
import sys
import time
from pathlib import Path

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
import checks  # noqa: E402
import sealtext
import statefile  # noqa: E402

sys.path.append(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "lib"))  # the product's names
import product  # noqa: E402

write_json = None
# A secret's value sealed under the install key where there is one,
# as signing keys and two-factor secrets are: set by the server.
seal = None               # bytes -> bytes, signing.seal
unseal = None             # bytes -> bytes, or raises signing.Locked
sealing = None            # () -> whether an install key is loaded now
released = None           # () -> whether this build carries a release's signature (workspace.release_signed)
# What reset() forgets beside the state it moves aside: the runner tokens,
# which are root's, behind the helper (runners.reset), set by server.py.
forget_runners = None
FILE = None

# key -> its default, its shape, and when a change takes: "now", applied by
# set_many. A switch, a text, a secret, or a whole number between its min
# and max.
KEYS = {
    # Off, the pickers offer only what has been proven: the git hosts, the
    # hypervisors and the provisioner's OS families that carry a vetting
    # note (the date and what proved them) in their catalog: the alpha
    # tier. On, every entry is offered, the unproven ones tagged dev, and
    # the header says dev. One tree behaves as two products: production
    # leaves this off, a dev instance turns it on, and an entry crosses
    # over when a lab suite or a real run proves it.
    "offer_unvetted": {"default": False, "kind": "bool", "applied": "now"},
    # Off, a session on a node reads only logs belonging to the work it is
    # doing: the CI runs for its project, and what its own test runs left.
    # The machine's own logs (the agent's journal, the runner's, the
    # terminal server's) are root's on that box and are not offered at all.
    #
    # On (DEBUG_MODE=1 where the controller starts; set here it is refused),
    # Controller's Debug page appears for an account with the debug grant,
    # where each space is granted the controller's diagnostics and the nodes
    # whose machine logs its sessions may read (prefs diag, log_from).
    # Nothing is granted by the mode itself: it only puts the question on
    # the screen. A node is not implicitly granted its own logs, because its
    # own journal is as much system level as any other machine's.
    "debug_mode": {"default": False, "kind": "bool", "applied": "now"},
    # First run: False from the moment the
    # owner is made until Finish on the setup page, which needs a node
    # enrolled and answering. While False the page shows only the setup
    # panel and the Nodes tab. True by default: a controller that never
    # went through the setup page is one already set up.
    "setup_done": {"default": True, "kind": "bool", "applied": "now"},
    # The disks and shares under Other disks and shares that the controller's
    # backup copies also go to, by their ids (a copy off
    # the machine), besides its own pools.
    "backup_also": {"default": "", "kind": "text", "shape": "line", "applied": "now"},
    # The home tunnel the controller runs itself (tunnel.py): the
    # public hostname a node off the LAN dials, the tunnel's token from
    # Zero Trust, and an API token with which the hostname's record and the
    # tunnel's rules are written rather than clicked. The two tokens are
    # secrets: kept here, never shown back, only said to be set.
    "tunnel_host": {"default": "", "kind": "text", "shape": "host", "applied": "now"},
    # A reverse proxy in front of the dashboard: its address, or
    # several and networks parted by spaces. Wrong passwords are then
    # counted against the address it passes on, not against the proxy, which
    # is everybody behind it. The install's own tunnel needs no entry.
    "trusted_proxies": {"default": "", "kind": "text", "shape": "line", "applied": "now"},
    # The vetted catalog's address: where index.json and index.sig are read from.
    "catalog_url": {"default": f"https://{product.DOMAIN}/cgi-bin/at/catalog/", "kind": "text", "shape": "url", "applied": "now"},
    # A test catalog's public key, for proving a catalog branch on a dev
    # instance before the maintainers sign it for everyone: an index under
    # this key is read beside one under theirs. A dev option, taken only
    # in debug mode and only by a build from a branch: a release's build
    # refuses it here and reads no index under it (server.catalog_test_keys).
    "catalog_test_key": {"default": "", "kind": "text", "shape": "key", "applied": "now"},
    # Whether a pack a person added themselves (sideloaded) may offer the
    # coding agent it brings: off, since an agent's
    # adapter decides what runs in every session of it and nobody vetted
    # this one; on for somebody trying an agent of their own before they
    # submit it to the catalog.
    "sideload_agents": {"default": False, "kind": "bool", "applied": "now"},
    "tunnel_token": {"default": "", "kind": "secret", "applied": "now"},
    "cf_api_token": {"default": "", "kind": "secret", "applied": "now"},
    # The dashboard's own connection (tls.py): http, self (the
    # install's own certificate) or acme (Let's Encrypt for the hostname,
    # by DNS-01 through the Cloudflare API token); "" is self where a
    # hostname is set and http otherwise. The hostname is the controller's
    # own public name; the email is the ACME account's.
    # The mail server the bell's rows go out through (reach.py):
    # Controller settings, Mail; the password sealed like the tokens.
    "smtp_host": {"default": "", "kind": "text", "shape": "host", "applied": "now"},
    "smtp_port": {"default": "", "kind": "text", "shape": "port", "applied": "now"},
    "smtp_security": {"default": "starttls", "kind": "text", "shape": "word", "applied": "now"},
    "smtp_user": {"default": "", "kind": "text", "shape": "line", "applied": "now"},
    "smtp_password": {"default": "", "kind": "secret", "applied": "now"},
    "smtp_from": {"default": "", "kind": "text", "shape": "line", "applied": "now"},
    "tls_mode": {"default": "", "kind": "text", "shape": "word", "applied": "now"},
    "tls_host": {"default": "", "kind": "text", "shape": "host", "applied": "now"},
    "tls_email": {"default": "", "kind": "text", "shape": "email", "applied": "now"},
    # The apps this controller offers its people (apps.py):
    # each one on fetches that app from the release matching this
    # controller's version, checks it and serves it from /apps; off, it is
    # neither fetched nor offered. Set first by the seed file a compose
    # generator writes (apps.seed), then here.
    "apps_android": {"default": True, "kind": "bool", "applied": "now"},
    "apps_vscode": {"default": True, "kind": "bool", "applied": "now"},
    "apps_companion": {"default": True, "kind": "bool", "applied": "now"},
    # Maintenance mode: while on, the owner alone signs in and is answered,
    # from the page, a phone or a session; every other account is told why
    # and stays signed in for after. Nodes are not accounts and keep running.
    "maintenance_mode": {"default": False, "kind": "bool", "applied": "now"},
    # The update window: when a newer release is applied by
    # itself, never by default; the day (daily, or one weekday) and the hour.
    # The backup password: the copies of the state on the
    # machine's pools are sealed under a key it derives; eight characters
    # at least, sealed here like every secret.
    "backup_password": {"default": "", "kind": "secret", "applied": "now"},
    # A GitHub token that may read AerieOS's repository, with which a
    # controller in debug mode sees and fetches unpublished (draft) builds;
    # debug mode's alone, cleared at a start without it.
    "release_token": {"default": "", "kind": "secret", "applied": "now"},
    "update_window": {"default": "", "kind": "choice", "applied": "now",
                      "choices": ["", "daily", "mon", "tue", "wed", "thu", "fri", "sat", "sun"]},
    # The release channel: normal is the releases as published; dev
    # takes the pre-releases CI publishes from a dev build too. Any install
    # picks it; one where nobody has picked follows its own build's kind
    # (server.py, a -dev. build the dev channel).
    "release_channel": {"default": "normal", "kind": "choice", "applied": "now", "choices": ["normal", "dev"]},
    # How often each check runs by itself (checks.py): weekly unless
    # an administrator says otherwise; Check now beside each runs it at once.
    **{f"check_{k}": {"default": "weekly", "kind": "choice", "applied": "now", "choices": ["daily", "weekly", "monthly", "off"]}
       for k in checks.KINDS},
    # This install counted on AerieOS's site (count.py): the release it runs,
    # once a week, and nothing that names it. On unless switched off.
    "count_install": {"default": True, "kind": "bool", "applied": "now"},
    "update_hour": {"default": 4, "kind": "number", "min": 0, "max": 23, "applied": "now"},
    # How many versions an update pushes out of its slot stay on the boot
    # menu, 0 for none; AerieOS alone.
    "os_keep": {"default": 3, "kind": "number", "min": 0, "max": 10, "applied": "now"},
    # The room a node keeps for itself: the disk left free under
    # which the bell warns and a build, a test or a container's rebuild is
    # refused (a tenth of a disk smaller than ten times this), the memory
    # in use over ten minutes past which the bell warns, and a memory limit
    # every container gets when its compose file sets none (0: none).
    "room_floor_gb": {"default": 10, "kind": "number", "min": 1, "max": 1000, "applied": "now"},
    "room_mem_pct": {"default": 92, "kind": "number", "min": 50, "max": 99, "applied": "now"},
    "container_mem_gb": {"default": 0, "kind": "number", "min": 0, "max": 1024, "applied": "now"},
    # Each account's conversation archive (transcripts.trim): the size past
    # which its oldest conversations the agents no longer have go, 0 for
    # never, and the days within which none goes whatever the size.
    "conv_archive_gb": {"default": 10, "kind": "number", "min": 0, "max": 10000, "applied": "now"},
    "conv_archive_days": {"default": 30, "kind": "number", "min": 0, "max": 3650, "applied": "now"},
}


# The debug and dev options exist only on a controller started with
# DEBUG_MODE=1: a switch for those who know, kept out
# of the env example, the template and the README on purpose. Without it the
# two switches read off and cannot be turned on, the Settings tab offers
# neither, and at start every option they opened (these two, and each
# project's Debug grants) is put back off, so setting it to 1 again starts
# from nothing granted.
DEBUG_KEYS = ("debug_mode", "offer_unvetted")
# ...and what only those allow, put back at a start without them: the
# token that reads unpublished builds, and the catalog's test key.
DEBUG_ONLY = ("release_token", "catalog_test_key")


def debug_available():
    return os.environ.get("DEBUG_MODE", "").strip() == "1"


def channel_picked():
    """The release channel someone picked, or "" where none has been."""
    return str(load().get("release_channel") or "")


def reset_debug():
    """Every debug and dev switch off, on a controller started without
    DEBUG_MODE=1. Whether anything was on."""
    with _lock:
        d = load()
        on = [k for k in DEBUG_KEYS if d.get(k) is True] + [k for k in DEBUG_ONLY if d.get(k) not in (None, KEYS[k]["default"])]
        for k in DEBUG_KEYS + DEBUG_ONLY:
            d.pop(k, None)
        if on:
            write_json(FILE, d)
    return bool(on)


def boot_channel():
    """The release channel a boot asked for (AERIE_RELEASE_CHANNEL, from a
    stick's aerieos.env), taken at start: dev picks the dev
    channel, so a stick made for it follows the pre-releases from its first
    start. Nothing for any other word. Whether it moved anything."""
    if os.environ.get("AERIE_RELEASE_CHANNEL", "").strip() != "dev":
        return False
    with _lock:
        d = load()
        if d.get("release_channel") == "dev":
            return False
        d.update(release_channel="dev")
        write_json(FILE, d)
    return True


def configure(*, write_json, state):
    globals().update(write_json=write_json)
    globals()["FILE"] = Path(state) / "settings.json"


_lock = statefile.on(lambda: FILE)


def load():
    # Read once while it is the same file (statefile.read_json):
    # every setting asked for reads it, a dozen times a status read.
    d = statefile.read_json(FILE)
    return d if isinstance(d, dict) else {}


URL_RE = re.compile(r"^https?://[^\s/?#]+(/[^\s]*)?$")
WORD_RE = re.compile(r"^[a-z0-9][a-z0-9_-]*$")
EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
HOST_RE = re.compile(r"^[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?(\.[a-z0-9]([a-z0-9-]{0,62}[a-z0-9])?)+$")
SECRET_MAX = 8000
SHAPE_WORDS = {"host": "a hostname like bb.example.com", "url": "an address like https://example.com/catalog/",
               "port": "a port from 1 to 65535", "word": "one of the choices the page offers",
               "email": "an email address like you@example.com", "line": "one line",
               "key": "a public key as 64 characters of 0-9 and a-f"}


def _parse(key, raw):
    """A setting's value out of a string or a JSON value, by its kind, or
    None when it cannot be read as one: an unreadable value is treated as
    unset rather than as an error on every read. A switch is true or false;
    a text is one line with the shape its key asks for (a hostname); a
    secret is one line, empty meaning none."""
    spec = KEYS.get(key, {})
    kind = spec.get("kind", "bool")
    if kind == "number":
        if isinstance(raw, bool) or raw is None:
            return None
        try:
            v = int(str(raw).strip())
        except ValueError:
            return None
        return v if spec["min"] <= v <= spec["max"] else None
    if kind == "text":
        if isinstance(raw, bool) or raw is None:
            return None
        # Each text has its own shape: a hostname, an address, a
        # port, a word, an email, or one line as typed.
        shape = spec.get("shape", "host")
        v = str(raw).strip()
        if v == "":
            return v
        if shape == "host":
            v = v.lower()[:253]
            return v if HOST_RE.match(v) else None
        if shape == "url":
            return v if len(v) <= 400 and URL_RE.match(v) else None
        if shape == "port":
            return v if v.isdigit() and 0 < int(v) < 65536 else None
        if shape == "word":
            v = v.lower()[:40]
            return v if WORD_RE.match(v) else None
        if shape == "email":
            return v if len(v) <= 254 and EMAIL_RE.match(v) else None
        if shape == "key":
            v = v.lower()
            return v if re.fullmatch(r"[0-9a-f]{64}", v) else None
        return v if len(v) <= 300 and v.isprintable() else None
    if kind == "choice":
        if isinstance(raw, bool) or raw is None:
            return None
        v = str(raw).strip().lower()[:40]
        return v if v in spec["choices"] else None
    if kind == "secret":
        if isinstance(raw, bool) or raw is None:
            return None
        v = str(raw).strip()
        return v if len(v) <= SECRET_MAX and "\n" not in v else None
    if isinstance(raw, bool):
        return raw
    s = str(raw).strip().lower()
    if s in ("1", "true", "yes", "on"):
        return True
    if s in ("0", "false", "no", "off", ""):
        return False
    return None


def secret(key):
    """A secret's value, for the code that uses it; effective() never
    carries it. Sealed, it is opened here; one this install cannot open
    (another install key, or none) reads as unset."""
    d = load()
    raw = d.get(key, "")
    if isinstance(raw, str) and sealtext.is_sealed(raw):
        try:
            raw = unseal(sealtext.unwrap(raw)).decode() if unseal else ""
        except Exception:                                   # noqa: BLE001 (Locked, or a damaged value: unset)
            return ""
    v = _parse(key, raw) if key in d else None
    return v if isinstance(v, str) else ""


def _sealed(v):
    """A secret's value as it is kept: sealed where there is an install key."""
    if v and seal and sealing and sealing():
        return sealtext.wrap(seal(v.encode()))
    return v


def seal_all(again=False):
    """Every secret kept open sealed, once the install has a key: at start.
    `again`, after the install key changed: every sealed one sealed
    once more, under today's key. Returns how many."""
    if not (seal and sealing and sealing()):
        return 0
    with _lock:
        d = load()
        n = 0
        for key, spec in KEYS.items():
            v = d.get(key)
            if spec["kind"] != "secret" or not isinstance(v, str) or not v:
                continue
            if not sealtext.is_sealed(v):
                d[key] = _sealed(v)
                n += 1
            elif again:
                try:
                    d[key] = _sealed(unseal(sealtext.unwrap(v)).decode())
                    n += 1
                except Exception:                           # noqa: BLE001 (one that cannot be opened stays as it is)
                    continue
        if n:
            write_json(FILE, d)
    return n


def effective():
    """{key: {"value", "source"}} from this file, else the default. `source` is
    what the tab says beside a field that has never been saved."""
    d = load()
    out = {}
    off = not debug_available()
    for key, spec in KEYS.items():
        if off and key in DEBUG_KEYS:
            out[key] = {"value": False, "source": "locked"}
        # Debug mode is the environment's: on exactly
        # when the controller was started with DEBUG_MODE=1, with nothing to
        # switch on in the page as well.
        elif key == "debug_mode":
            out[key] = {"value": True, "source": "env"}
        elif key in d and _parse(key, d[key]) is not None:
            out[key] = {"value": _parse(key, d[key]), "source": "settings"}
        else:
            out[key] = {"value": spec["default"], "source": "default"}
        # A secret is never shown back: the tab learns that one is set,
        # sealed or not.
        if spec["kind"] == "secret":
            sealed = isinstance(d.get(key), str) and sealtext.is_sealed(d[key])
            out[key] = {"value": "", "set": sealed or bool(out[key]["value"]),
                        "source": "settings" if sealed else out[key]["source"]}
    return out


def get(key):
    return effective()[key]["value"]



def set_many(changes):
    """Save the given keys. Refuses an unknown key or a value not of its
    kind, and applies what applies live."""
    if not isinstance(changes, dict) or not changes:
        return {"error": "nothing to set"}
    parsed = {}
    for key, raw in changes.items():
        if key not in KEYS:
            return {"error": f"not a setting: {key}"}
        if key in DEBUG_KEYS and not debug_available() and _parse(key, raw) is True:
            return {"error": "the debug and dev options are not available on this controller"}
        if key == "debug_mode":
            return {"error": "debug mode is on while the controller is started with DEBUG_MODE=1, and off otherwise"}
        if key == "release_token" and str(raw or "").strip() and not debug_available():
            return {"error": "a token for unpublished builds is taken only on a controller in debug mode"}
        if key == "catalog_test_key" and str(raw or "").strip():
            if not debug_available():
                return {"error": "a test catalog's key is taken only on a controller in debug mode"}
            if released and released():
                return {"error": "a test catalog's key is never taken by a released build: it reads the maintainers' catalog alone"}
        v = _parse(key, raw)
        if v is None:
            kind = KEYS[key]["kind"]
            return {"error": f"{key} takes true or false" if kind == "bool"
                    else f"{key} is {SHAPE_WORDS[KEYS[key].get('shape', 'host')]}" if kind == "text"
                    else f"{key} is a whole number from {KEYS[key]['min']} to {KEYS[key]['max']}" if kind == "number"
                    else f"{key} is one of {', '.join(x or 'off' for x in KEYS[key]['choices'])}" if kind == "choice"
                    else f"{key} is one line"}
        parsed[key] = _sealed(v) if KEYS[key]["kind"] == "secret" else v
    with _lock:
        d = load()
        d.update(parsed)
        write_json(FILE, d)
    return {"ok": True, "set": sorted(parsed)}


def payload():
    return {"settings": effective(), "debug_available": debug_available(),
            "meta": {k: {"applied": s["applied"]} | ({"min": s["min"], "max": s["max"]} if s["kind"] == "number" else {})
                     for k, s in KEYS.items()}}


def reset_state(state):
    """Start over: everything in the state directory moved into a dated
    directory beside it, never deleted. `.reset-<stamp>` holds what was
    there (accounts, nodes, project settings, git tokens, the notebook,
    memories, logs), so a reset pressed by mistake is a move back rather
    than a loss; earlier resets' directories are left where they are.
    Project files are not in here at all. Returns {dest, kept}: where it
    went, and the names that stayed because they could not be moved (the
    runner tokens' root-only store, a volume's mountpoint, anything the
    filesystem refused), which the caller says rather than hides. A refusal
    on one entry never stops the rest: a half-moved state that also stopped
    is the worst of both.

    From its first move no other thread of this process writes a state file
    into the folder, as during a landing (statefile.landing_begins): the
    requests still served until the restart hold the state that is going,
    and a record one of them wrote back into the emptied folder would be all
    the next start found there, a used state with no stamp, which it
    refuses. It stays so until the process restarts; a reset that could not
    begin lets the writes go on."""
    state = Path(state)
    dest = state / time.strftime(".reset-%Y%m%d-%H%M%S")
    statefile.landing_begins(state)
    try:
        dest.mkdir()
        entries = sorted(state.iterdir())
    except OSError:
        statefile.landing_over()
        raise
    kept = []
    for p in entries:
        if p.name.startswith(".reset-"):
            continue
        if p.name in RESET_KEEPS:
            kept.append(p.name)
            continue
        try:
            shutil.move(str(p), str(dest / p.name))
        except OSError:
            kept.append(p.name)
    return {"dest": dest, "kept": kept}


# Left where they are by a reset: the runner tokens' store is root's and the
# mountpoint of a volume, and mint-runner-token --reset empties it instead.
RESET_KEEPS = ("runner-tokens",)


def reset(state):
    """Start over at onboarding: the controller's own state moved aside
    (accounts, nodes, project settings, git tokens, the notebook, memories,
    logs), project files untouched. The runner tokens are root's, behind the
    helper: forgotten there, since the nodes they were for are being
    forgotten here. (payload, status); the server re-executes itself after
    a 200, so the next page is Create the owner."""
    try:
        moved = reset_state(state)
    except OSError as e:
        return {"error": f"could not move the state aside: {e}"}, 500
    forgot = forget_runners()
    kept = [k for k in moved["kept"] if not (k == "runner-tokens" and forgot)]
    return {"ok": True, "moved_to": str(moved["dest"]), "kept": kept}, 200
