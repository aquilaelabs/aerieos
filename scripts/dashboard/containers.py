"""Containers AerieOS did not build from a project's compose file.

Three things a machine whose job is running containers has on it that are
not a project's dev instance: whatever is on the daemon already (the
operator asked for a manager, not a list of what AerieOS happens to have
made), the containers written from a compose file on the Containers page with no
project behind them (a stack is a name, a compose file and an environment,
the shape every other Docker front end uses), and the record of which
project a container AerieOS did not start belongs to, kept by name on
its node. Their controls address a CONTAINER by name rather than a project,
which is why they sit apart from the instance's build and run: one verb and
one name, looked up again on the daemon before anything is acted on.

Its own file since 25 Sep. devapp.py held all of it and was 4,400 lines, and
the house rule is one module per feature beside server.py: what is shared,
the store, the node block, the docker runner and the env files, it reads
from devapp, which does not know this file exists. server.py holds only the
routes.
"""

import contextlib
import json
import os
import re
import sys
import tempfile
import threading
import time

_here = os.path.dirname(os.path.abspath(__file__))
if _here not in sys.path:
    sys.path.insert(0, _here)
import devapp  # noqa: E402
import timing  # noqa: E402
from fields import field  # noqa: E402

# What the verbs at the foot need from the rest of the server, set by
# server.py: a project's Run its container dial, the account store, the
# asking (phone.ask_rebuild), and the sessions' networks told when a
# container changes hands.
dial = None
users = None
ask_rebuild = None
net_nudge = None
# Whether a node's published ports are meant to stay on it (nodes.ports_local_on).
ports_local = None
# Each container's last hour on a node, by name (nodes.ctr_spark).
ctr_spark = None


def _targets(name):
    """The containers `name` means, as the daemon reports them now: the one
    it lists under that name or id, else every container of the instance or
    written container the Containers page lists as `name`.

    The rule every executing surface here follows: what reaches a command
    line is a string this server handed out. A name typed by somebody, or
    remembered by a page from a listing five minutes old, is not that, so it
    is looked up again before it is used.

    The second half is what `aerie devapp list` prints: an instance under its
    compose name, whose containers are named for it and its services
    (meadowpress-dev-meadowpress-1). Looked up by container name alone, that
    name found nothing, and a project's own dev instance was refused to its
    session as not its own, its log with it (reports #4, #6 and #9).
    """
    got = devapp.containers().get("containers") or []
    one = [c for c in got if name and (c.get("name") == name or c.get("id") == name)]
    if one:
        return one[:1]
    row = devapp.row_named(name)
    if not row:
        return []
    pn = devapp._pname(*row)
    return [c for c in got if c.get("project") == pn]


def _known_container(name):
    """The container the daemon just reported under this name, or None: the
    first of what the name means, which for an instance is one of its
    services (its project is the instance's, so a row's owner is read off
    it the same)."""
    return (_targets(name) or [None])[0]


BOOT_CTL = ("boot-on", "boot-off")
# Onto the LAN and off it again: an administrator's, read by the wall
# the node's agent keeps around each project's containers.
LAN_CTL = ("lan-on", "lan-off")


def container_ctl(name, what):
    """Start, stop or restart one container on the picked node.

    Any container, not only ours. The operator asked for a manager rather
    than a list of what AerieOS happens to have made, and a machine whose
    only job is running containers is the place that is safe: the daemon is
    the sandbox VM's, and the guard above is why the reach is one verb and
    one name rather than the docker CLI.
    """
    if what not in devapp._CTL_OK and what not in BOOT_CTL:
        return {"error": f"a container is started, stopped or restarted, or set to start on boot or not, "
                         f"not {what!r}"}
    cs = _targets(name)
    if not cs:
        return {"error": f"no container called {name} on this daemon now: the list is "
                         "read again before anything is acted on, and it has moved"}
    if what in BOOT_CTL:
        # Start on boot: the restart policy, on every container the
        # name means, and kept for an instance so a rebuild keeps it.
        on = what == "boot-on"
        r = devapp._run([devapp.DOCKER, "update", "--restart", "unless-stopped" if on else "no",
                         *[c.get("name") or c.get("id") for c in cs]], timeout=60)
        if r["code"] != 0:
            return {"error": devapp._why_not(r["out"]) or "docker update failed"}
        devapp.boot_known([c.get("id") for c in cs], "unless-stopped" if on else "no")
        for proj in {c.get("project") for c in cs if c.get("ours")}:
            devapp.remember_boot(proj, on)
        did = ", ".join(c.get("name") or c.get("id") for c in cs)
        return {"ok": True, "out": f"{did} {'starts' if on else 'no longer starts'} when the node starts"}
    # Every container the name means: an instance's services together.
    r = devapp._run([devapp.DOCKER, what, *[c.get("name") or c.get("id") for c in cs]], timeout=60)
    if r["code"] != 0:
        return {"error": devapp._why_not(r["out"]) or f"{what} failed"}
    did = ", ".join(c.get("name") or c.get("id") for c in cs)
    return {"ok": True, "out": f"{what}ped {did}" if what == "stop" else f"{what}ed {did}"}


def container_lan(name, nid, on):
    """Let every container `name` means on node `nid` reach the LAN, or keep
    it off again: kept by the key the wall names it by (an instance's
    compose project, any other container's name), so a rebuild keeps it,
    and told to the node at once."""
    cs = _targets(name)
    if not cs:
        return {"error": f"no container called {name} on this daemon now: the list is "
                         "read again before anything is acted on, and it has moved"}
    keys = {(c.get("project") if c.get("ours") else "") or c.get("name") or c.get("id") for c in cs}
    devapp.set_lan(nid or devapp._node_here(), keys, on)
    net_nudge()
    did = ", ".join(sorted(keys))
    return {"ok": True, "out": f"{did} {'reaches' if on else 'no longer reaches'} the network around its node"}


def owned_container(name):
    """The container the daemon reports under `name` now, with the project
    it belongs to: (None, "") when there is none. On the node the current
    block addresses."""
    c = _known_container(name)
    return (c, listed_owner(c)) if c else (None, "")


def ctl_on(node, name, what):
    """container_ctl on a named node, for a caller that opened no block of
    its own: Allow on a session's ask to start, stop or restart one."""
    with devapp.on_node(node or None):
        return container_ctl(name, what)


def container_logs(name, lines=None):
    """The tail of one container's log, timestamped.

    What a person opens a docker list to read. Timestamps because the
    question is almost always "when did it do that", and a tail because a
    page is not a download: LOG_LINES is what a restart loop needs to be
    legible.
    """
    cs = _targets(name)
    if not cs:
        return {"error": f"no container called {name} on this daemon now"}
    n = str(int(lines or devapp.LOG_LINES))
    parts = []
    for c in cs:
        r = devapp._run([devapp.DOCKER, "logs", "--tail", n, "--timestamps",
                         c.get("name") or c.get("id")], timeout=30)
        # A container that has said nothing is not an error, and neither is
        # one whose log the daemon answered on stderr: docker writes a
        # container's own stderr there, which for most images is most of
        # the log.
        if r["code"] != 0 and not (r["out"] or "").strip():
            return {"error": devapp._why_not(r["out"]) or "could not read the log"}
        # An instance's services, each under its name; one container, as it is.
        parts.append((f"== {c.get('name') or c.get('id')} ==\n" if len(cs) > 1 else "")
                     + (r["out"] or ""))
    return {"ok": True, "name": name if len(cs) > 1 else (cs[0].get("name") or cs[0].get("id")),
            "text": "\n".join(parts)[-60000:]}


COMPOSE_MAX = 200_000            # a compose file is a page, not a payload


def name_free(name):
    """Why a container cannot be made under `name`, or "": one the store
    has, or a name another project's instance resolves to. Asked before a
    session's request reaches the bell as well as by create_container, so an
    administrator is not asked to decide on a request no answer can build.
    The way forward is named rather than "pick another name": the
    usual reason to ask again under a name is to change that container,
    and a second name is a second container on the same data."""
    slug = devapp._slug(name) or ""
    if slug in devapp._load():
        return f"{slug} already exists here, so change that container rather than asking for it again"
    return devapp.name_clash(slug, devapp.MAIN)


# A build declared anywhere in the text, flow style included: the only case
# the check below has anything to ask compose about.
_BUILD_KEY = re.compile(r"\bbuild\s*:")


def _contexts(compose_text, env, where):
    """{service: (build context, inline)} as compose resolves them with
    `where` as the project directory and `env` as the env file, the way
    create's own call is made; None when compose cannot read the file."""
    cf = os.path.join(os.path.dirname(env), os.path.basename(where) + ".yml")
    try:
        with open(cf, "w", encoding="utf-8") as fh:
            fh.write(devapp.env_to_instance(compose_text, env))
    except OSError:
        return None
    r = devapp._run([devapp.DOCKER, "compose", "--project-name", "bb-buildcheck",
                     "--project-directory", where, "-f", cf, "--env-file", env,
                     "config", "--format", "json"], timeout=30)
    raw = r["out"] or ""
    i = raw.find("{")
    if r["code"] != 0 or i < 0:
        return None
    try:
        cfg = json.JSONDecoder().raw_decode(raw[i:])[0]
    except ValueError:
        return None
    out = {}
    for svc, sv in ((cfg.get("services") if isinstance(cfg, dict) else None) or {}).items():
        b = sv.get("build") if isinstance(sv, dict) else None
        if isinstance(b, dict):
            out[svc] = (str(b.get("context") or "."), bool(b.get("dockerfile_inline")))
    return out


def relative_builds(compose_text, env_text=""):
    """The services of a compose file that would build from a relative
    context: for a container written here that is its own data directory,
    which is empty, since compose resolves a relative path against the
    project directory it is handed and such a container has no project tree
    behind it. Asked of compose itself, twice, with two scratch
    directories standing in for the data directory: a context that moves
    with the project directory is relative, however it was written (a bare
    `build: .`, `..`, a context key, the default context, a variable), and
    one that stays put is an absolute path or a URL. A context compose
    leaves unresolved (the harness's stub) counts as relative. Empty when
    nothing is built from a path, for a dockerfile_inline, and when compose
    cannot read the file, which create refuses in its own words."""
    if not _BUILD_KEY.search(compose_text or ""):
        return []
    with tempfile.TemporaryDirectory(prefix="bb-buildcheck-") as tmp:
        env = os.path.join(tmp, ".env")
        try:
            with open(env, "w", encoding="utf-8") as fh:
                fh.write(env_text or "")
        except OSError:
            return []
        one = _contexts(compose_text, env, os.path.join(tmp, "one"))
        two = _contexts(compose_text, env, os.path.join(tmp, "two", "deeper"))
    if one is None or two is None:
        return []
    out = []
    for svc, (ctx, inline) in sorted(one.items()):
        if inline or "://" in ctx or ctx.startswith("git@"):
            continue
        if not ctx.startswith("/") or two.get(svc, (ctx, False))[0] != ctx:
            out.append(svc)
    return out


def build_refusal(name, compose_text, env_text=""):
    """Why a container written here would build nothing, or "": said by
    create and by Edit, and before a session's ask reaches anybody's bell."""
    svcs = relative_builds(compose_text, env_text)
    if not svcs:
        return ""
    # Compose resolves a relative path against the container's own data
    # directory, which is empty: a space's own code goes into Docker from the
    # compose file at the space's root, sent from its Artifacts view.
    return (f"{name or 'this container'} builds {', '.join(svcs)} from a relative path, which a container "
            "written here has no tree for: build from an absolute path or a git URL, or send the space's "
            "own compose file to Docker from its Artifacts view")


def kept_settings(names):
    """The env each of `names` was removed with, where the name is free
    again and its env file is kept ({name: {VAR: value}}): what New
    container starts a remake from, as Remove promises ("its env file and
    data stay for a remake"), so the remade one runs as the account that
    owns the data it finds, on the ports and folders it had."""
    out = {}
    for n in names:
        slug = devapp._slug(n) or ""
        if not slug or slug in out or name_free(slug):
            continue
        vals = {}
        for line in devapp.read_env(slug).splitlines()[:200]:
            k, eq, v = line.partition("=")
            if eq and re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]{0,63}", k.strip()):
                vals[k.strip()] = v.strip().strip("'\"")[:500]
        if vals:
            out[slug] = vals
    return out


def create_container(name, compose_text, env_text="", node="", for_project="", app=None):
    """A container from a compose file written here, with no project behind it.

    The shape every other Docker front end uses: a stack is a name, a compose
    file and an environment. Labels are not a third field: in compose they
    live in the YAML, and a separate box for them would be inventing a concept
    this format does not have.

    Validated before it is registered, by asking compose itself to parse it:
    a file that does not resolve is a container that cannot start, and finding
    that out at Build time means the failure arrives one screen away from the
    text that caused it.
    """
    slug = devapp._slug(name)
    if not slug:
        return {"error": "a container needs a name with a letter or digit in it"}
    if not (compose_text or "").strip():
        return {"error": "a compose file is needed"}
    if len(compose_text) > COMPOSE_MAX:
        return {"error": f"that compose file is over {COMPOSE_MAX // 1000}kB"}
    # On its project's node and nowhere else (devapp.on_project_node); one
    # for no project lives on the node it was made on, which the dialog
    # names and a request that did not gets from the block it runs in.
    if for_project and for_project != devapp.SYSTEM:
        why, node = devapp.on_project_node(for_project, node)
        if why:
            return {"error": why}
    node = node or devapp._node_here()
    with devapp._lock:
        why = name_free(slug)
        if why:
            return {"error": why}
    d = devapp.containers_dir(slug)
    try:
        d.mkdir(parents=True, exist_ok=True)
        (d / "docker-compose.yml").write_text(compose_text, encoding="utf-8")
    except OSError as e:
        return {"error": f"could not write it: {e}"}
    # Registered before the check, because the check goes through _compose()
    # and that reads the record to know where the file is. Removed again if
    # the file turns out not to parse, so a refusal leaves nothing behind.
    with devapp.edit_rec(slug, devapp.MAIN, create=True) as rec:
        rec["source"] = "file"
        # Not listed while compose reads it: a manager listing that landed
        # in this window drew a row for a container that was then refused.
        # A time, so a record left by a restart mid-check is listed
        # again after PENDING_S rather than hidden with its name taken.
        rec["pending"] = int(time.time())
        if node:
            rec["node"] = str(node)
        # The project it belongs to (owner_of): a dev radarr for a media
        # project is that project's, listed in its notebook and reachable
        # by its sessions. None when not given, which is the default here.
        if for_project:
            rec["for"] = str(for_project)[:100]
    if (env_text or "").strip():
        devapp.write_env(slug, env_text, devapp.MAIN)
    with devapp.on_node(devapp._instance_node(slug, devapp.MAIN)):
        r = devapp._run(devapp._compose(slug, devapp.MAIN, "config", "-q"), timeout=30)
    if r["code"] != 0:
        devapp.forget_container(slug)
        return {"error": ("compose will not read that:\n" + r["out"]).strip()[-600:]}
    # ...and a file that reads but builds from its own empty data directory
    # is a container that can never be built, taken away the same way.
    why = build_refusal(name, compose_text, env_text)
    if why:
        devapp.forget_container(slug)
        return {"error": why}
    # Made from an app: which one, at which pin and with which
    # fields, kept beside its compose file, so Configure opens on its panel.
    if app:
        keep_app(slug, app)
    with devapp._lock:
        d3 = devapp._load()
        ((d3.get(slug) or {}).get(devapp.MAIN) or {}).pop("pending", None)
        devapp.write_json(devapp.FILE, d3)
    devapp._bump()
    return {"ok": True, "project": slug, "instance": devapp.MAIN,
            "name": devapp._pname(slug, devapp.MAIN)}


# ---- a container made from an app ------------------------------------------
# What a container made from an app keeps of it: app.json
# beside its compose file, nasapps.snapshot's record. Edited by hand, it
# is taken away and the container is a written one like any other.
# `taken`, where it is there, is the container's own: {image name: {tag,
# digest}} for each image its Update took from the registry ahead of the
# app's entry (moves, repin).
APP_FILE = "app.json"


def keep_app(name, snap):
    """Keep the app a container was made from, or take it away with none."""
    f = devapp.containers_dir(name) / APP_FILE
    try:
        if snap:
            f.write_text(json.dumps(snap), encoding="utf-8")
        else:
            f.unlink(missing_ok=True)
    except OSError:
        pass


def app_of(name):
    """The app container `name` was made from, as kept, or None."""
    try:
        d = json.loads((devapp.containers_dir(name) / APP_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    return d if isinstance(d, dict) and d.get("id") and isinstance(d.get("fields"), list) else None


def made_from_app(name):
    """Whether the container `name` still has the app it was made from."""
    return bool(name and app_of(name))


def taken_of(snap):
    """{image name: {tag, digest}} of the images a kept app's container
    took from the registry itself, read from its record and held to their
    shape; {} for a record that says none."""
    import imageregistry
    raw = (snap or {}).get("taken")
    out = {}
    for name, v in (raw.items() if isinstance(raw, dict) else ()):
        if isinstance(name, str) and isinstance(v, dict) and isinstance(v.get("tag"), str) and v["tag"] \
                and isinstance(v.get("digest"), str) and imageregistry.DIGEST.fullmatch(v["digest"]):
            out[name] = {"tag": v["tag"], "digest": v["digest"]}
    return out


def apps_held(nid, but=""):
    """What the containers already made hold, so another made from the same
    app is offered its own: every name the store has, and the ports the ones
    made from an app on node `nid` publish there, read from their
    environment, and the apps they were made from. One still pulling its
    image, or stopped, answers on nothing, so asking the node alone let a
    second take its port. `but` is a container whose own are not counted
    (the one being saved)."""
    import nasapps
    store = devapp._load()
    ports, apps = set(), set()
    for name in store:
        snap = app_of(name) if nid and name != but else None
        if not snap or devapp.instance_node(name, devapp.MAIN) != nid:
            continue
        apps.add(snap["id"])
        vals = nasapps.env_values(devapp.read_env(name, devapp.MAIN))
        for v in [f["var"] for f in snap["fields"] if f.get("kind") == "port"] + (["PORT"] if "PORT" in (snap.get("own") or []) else []):
            if str(vals.get(v) or "").isdigit():
                ports.add(int(vals[v]))
    return {"names": sorted(store), "ports": sorted(ports), "apps": sorted(apps)}


def app_made(req, a, node="", keep=None, name=""):
    """An app's compose file and environment from what its panel sent:
    {compose, env, app, routers} or {error}. `a` is the app as the Library
    holds it or as a container kept it; `keep` the container's values on an
    edit, so a secret is made once and a port it holds is its own; `name`
    the container's, whose own key a router field takes at the router
    picked, `routers` the nodes whose routers it uses."""
    import nasapps
    import router
    extra, why = nasapps.extra_env(a, req.get("env"))
    if why:
        return {"error": why}
    used = set()

    def at(v):
        nid = router.which(v) if str(v).startswith("http") else str(v)
        used.add(nid)
        return router.container_key(nid, devapp._slug(name), "")
    r = nasapps.render_with(a, req.get("values"), field(req, "ids") or "1000:1000", field(req, "tz") or "UTC", req.get("port"), keep, router=at)
    if r.get("error"):
        return r
    held = apps_held(node, but=devapp._slug(name) or "")
    # One on the machine's own network answers on its own port, which is not
    # picked: a second of it on the same node has nothing to answer on.
    if a.get("network") == "host" and a.get("id") in held["apps"]:
        return {"error": f"{a.get('name') or a['id']} answers on the machine's own network, on port {a.get('port')}, and another on that node already does: make this one on another node"}
    busy = nasapps.ports_taken(a, r["values"], node, keep, held=held["ports"])
    if busy:
        return {"error": f"port {busy[0]} is taken on that node already: pick another for {a.get('name') or 'the app'}"}
    return {"compose": a.get("compose") or "", "env": r["env"] + extra, "app": nasapps.snapshot(a), "routers": sorted(used)}


def app_view(name, env_text):
    """What Configure draws for a container made from an app: its kept app
    with each value read back from the environment, the other variables
    apart, and whether the Library holds a newer definition of it. None for
    a container made any other way."""
    import nasapps
    snap = app_of(name)
    if not snap:
        return None
    import router
    vals = nasapps.env_values(env_text)
    mine = {v for f in snap["fields"] for v in (f["var"], f.get("key")) if v} | set(snap.get("own") or [])
    # A router field reads back as the node whose router its address is.
    for f in snap["fields"]:
        if f.get("kind") == "router" and vals.get(f["var"]):
            vals[f["var"]] = router.which(vals[f["var"]]) or ""
    extra = [ln for ln in str(env_text or "").splitlines() if ln.strip() and ln.partition("=")[0].strip() not in mine]
    now = next((a for a in nasapps.catalog() if a["id"] == snap["id"]), None)
    # Newer: kept from another pin since, and its file or its fields differ.
    newer = bool(now) and (now.get("commit") or now.get("at")) != (snap.get("commit") or snap.get("at")) \
        and (now.get("compose") != _compose_of(name) or now.get("fields") != snap.get("fields"))
    return {**snap, "values": {k: v for k, v in vals.items() if k in mine}, "extra": "\n".join(extra) + ("\n" if extra else ""),
            "newer": {"commit": now.get("commit") or "", "fields": now["fields"], "own": now["own"], "compose": now["compose"]} if newer and now else None}


# ---- an image its entry names by another digest ------------------------------
# Update, for a container that runs an image by digest, means that its
# entry names another: the app it was made from, as the Library holds it
# now, or the service of AerieOS's it is. An image the container still runs
# by its tag alone moves the same way once its entry names a digest for it.
# A container made from an app is offered the registry's too: the digest
# its image's tag serves now, where the last check found another than the
# one it runs (imagecheck's `pinned`), with no wait for its entry (moves).
def images_moved(mine, entry):
    """{reference: the entry's} for each image reference of `mine` (a
    compose file's) that the entry names otherwise: the same image, by its
    name, under a digest that is not the one it runs. An image the entry
    names twice, or not at all, or with no digest, is left alone."""
    import packformat
    by_name = {}
    for ref in entry:
        parts = packformat.image_parts(ref)
        if parts and parts["digest"]:
            by_name.setdefault(parts["name"], []).append(ref)
    out = {}
    for ref in mine:
        parts = packformat.image_parts(ref)
        to = by_name.get(parts["name"]) if parts else None
        if to and len(to) == 1 and to[0] != ref:
            out[ref] = to[0]
    return out


def entry_images(name, kept=None):
    """The images the entry a written container came from names now: the
    Library's kept app it was made from, or, for one of AerieOS's own, its
    service's. `kept` is nasapps._all(), read here when not handed in.
    [] for a container that came from neither (a space's own,
    one written by hand), and for a service whose own page moves its image."""
    import packformat
    import services
    if not name or not devapp.is_file_source(name):
        return []
    if devapp.owner_of(name, devapp.MAIN) == devapp.SYSTEM:
        nid = devapp._instance_node(name, devapp.MAIN) or ""
        kind = services.container_names(nid).get(name, "") if nid else ""
        if not kind or not services.updates(kind):
            return []
        return list(services.images(services.module(kind).pack().get("name", "")).values())
    snap = app_of(name)
    if not snap:
        return []
    import nasapps
    now = (nasapps._all() if kept is None else kept).get(snap["id"])
    return packformat.compose_images(now.get("compose")) if now else []


def entry_moved(name, kept=None):
    """images_moved for the container `name`: what its Update would write.
    `kept` is the Library's apps where the caller has read them already
    (a page of rows reads them once)."""
    import packformat
    entry = entry_images(name, kept)
    return images_moved(packformat.compose_images(_compose_of(name)), entry) if entry else {}


# Where a move comes from, as the row says it: the app's entry, as the
# Library holds it, or the registry, asked what the image's tag serves.
CATALOG, REGISTRY = "catalog", "registry"


def _served(name):
    """{reference: digest} of the images of the container `name` whose tag
    served another digest than they are held by, at the last check."""
    import imagecheck
    import imageregistry
    out = {}
    for p in imagecheck.of(devapp._pname(name, devapp.MAIN)).get("pinned") or []:
        if isinstance(p, dict) and isinstance(p.get("image"), str) and imageregistry.DIGEST.fullmatch(str(p.get("to") or "")):
            out[p["image"]] = p["to"]
    return out


def moves(name, kept=None):
    """What Update on the row of the container `name` would write:
    {reference: {"to": reference, "from": CATALOG, REGISTRY or ""}}, each
    key an image reference of its compose file. One of AerieOS's own
    moves to what its service names, from "". One made from an app moves:

    - to its entry's reference where that names another tag, which is the
      catalog's move to another version;
    - else to the digest its own tag serves now, where the last check of
      the registry found another than the one it runs: the entry's own
      reference where that is the digest served, the registry's otherwise;
    - else to its entry's digest, unless the one it runs is one its own
      Update took from the registry (taken_of). The registry served that
      one after the entry was written and serves it still, so the entry's
      would be an older image put back.

    `kept` is the Library's apps where the caller has read them already."""
    import packformat
    out = {ref: {"to": to, "from": ""} for ref, to in entry_moved(name, kept).items()}
    if not name or not devapp.is_file_source(name) or devapp.owner_of(name, devapp.MAIN) == devapp.SYSTEM:
        return out
    snap = app_of(name)
    if not snap:
        return out
    served, took = _served(name), taken_of(snap)
    for ref in packformat.compose_images(_compose_of(name)):
        parts = packformat.image_parts(ref)
        entry = packformat.image_parts(out[ref]["to"]) if ref in out else None
        if not parts or not parts["tag"] or not parts["digest"] or (entry and entry["tag"] != parts["tag"]):
            if entry:
                out[ref]["from"] = CATALOG
            continue
        now = served.get(ref)
        if now and now != parts["digest"]:
            out[ref] = {"to": out[ref]["to"], "from": CATALOG} if entry and entry["digest"] == now \
                else {"to": f"{parts['name']}:{parts['tag']}@{now}", "from": REGISTRY}
        elif entry and took.get(parts["name"]) == {"tag": parts["tag"], "digest": parts["digest"]}:
            del out[ref]
        elif entry:
            out[ref]["from"] = CATALOG
    return out


def move_said(move):
    """One move as its row says it: the image by its name and tag, and
    which it would take where there are two to tell apart."""
    import packformat
    said = packformat.image_said(move["to"])
    return said + {CATALOG: " (the catalog's pin)", REGISTRY: " (from its registry)"}.get(move.get("from"), "")


def held_images(name, compose):
    """An app's newer definition as the container `name` takes it:
    (compose, taken). Each image the container took from the registry
    itself and still runs keeps that digest where the definition names the
    same tag under another, unless the last check found the registry
    serving the definition's own; `taken` is the record of the ones kept."""
    import packformat
    took = taken_of(app_of(name))
    if not took:
        return compose, {}
    runs = {}
    for ref in packformat.compose_images(_compose_of(name)):
        parts = packformat.image_parts(ref)
        if parts and took.get(parts["name"]) == {"tag": parts["tag"], "digest": parts["digest"]}:
            runs[parts["name"]] = ref
    served, moved, keep = _served(name), {}, {}
    for ref in packformat.compose_images(compose):
        parts = packformat.image_parts(ref)
        mine = runs.get(parts["name"]) if parts else None
        if not mine or parts["tag"] != took[parts["name"]]["tag"]:
            continue
        if ref != mine and served.get(mine) == parts["digest"]:
            continue
        keep[parts["name"]] = took[parts["name"]]
        if ref != mine:
            moved[ref] = mine
    return (packformat.compose_repinned(compose, moved) if moved else compose), keep


# entries_behind's last answer and what it was worked out from: every
# status read asks, and the answer moves only when one of the files it
# reads does.
_behind = {"key": None, "names": (), "nids": (), "rows": []}
_behind_lock = threading.Lock()


def _behind_key(names, nids):
    """What entries_behind reads, as each is on disk now: the containers'
    store, the Library's kept apps, the services' images, the registry's
    last check, each written container's compose file and the app it was
    made from, and the names the services' containers go by on the nodes
    that hold one. None where
    the store is not a file to look at, which nothing is kept for."""
    import imagecheck
    import nasapps
    import services
    import statefile
    if not devapp.FILE or not devapp.STATE:
        return None
    return (statefile.sig(devapp.FILE), statefile.sig(nasapps.FILE) if nasapps.FILE else None, statefile.sig(services.IMAGES_FILE),
            statefile.sig(imagecheck._file()) if imagecheck.STATE else None,
            tuple((n, statefile.sig(devapp.containers_dir(n) / "docker-compose.yml"), statefile.sig(devapp.containers_dir(n) / APP_FILE))
                  for n in names),
            tuple((nid, tuple(sorted(services.container_names(nid).items()))) for nid in nids))


def entries_behind():
    """The written containers whose Update would move an image their file
    holds by its digest (moves), for the bell's row beside the registry's
    (imagecheck.attention): [(its name, its node's id, the space it is
    under, [each image as its row names it])]. An image is said by its
    name and tag: the digest is the row's to show, not a notice's. The
    answer is kept while every file it was read from is as it was
    (_behind_key), so a status read costs a look at each and no parse."""
    with _behind_lock:
        held = dict(_behind)
    if held["key"] is not None and held["key"] == _behind_key(held["names"], held["nids"]):
        return list(held["rows"])
    import nasapps
    import packformat
    kept, out = nasapps._all(), []
    store = devapp._load()
    # Only a written container has an entry: the rest are never read.
    names = tuple(p for p, insts in sorted(store.items())
                  if devapp.MAIN in insts and insts[devapp.MAIN].get("source") == "file")
    nids = tuple(sorted({str(store[p][devapp.MAIN].get("node") or "") for p in names} - {""}))
    key = _behind_key(names, nids)
    for project, insts in sorted(store.items()):
        if devapp.MAIN not in insts:
            continue
        moved = moves(project, kept)
        if not moved:
            continue
        said = []
        for to in (m["to"] for m in moved.values()):
            parts = packformat.image_parts(to) or {}
            said.append((parts.get("name") or str(to)[:120]) + (f":{parts['tag']}" if parts.get("tag") else ""))
        out.append((devapp._pname(project, devapp.MAIN), devapp._instance_node(project, devapp.MAIN) or "",
                    devapp.owner_of(project, devapp.MAIN) or project, said))
    # Kept only where nothing it read moved while it was read.
    if key is not None and key == _behind_key(names, nids):
        with _behind_lock:
            _behind.update(key=key, names=names, nids=nids, rows=list(out))
    return out


# The rebuilds that are an Update's second half, by their job's id. One of
# AerieOS's own writes its file and rebuilds, so its job is a rebuild like any
# other and only this says what it is for. In memory: a controller restarted
# while one runs forgets it, and the row then reads as any rebuilding one.
_update_jobs = set()


def update_began(job):
    """The job `job` is the rebuild an Update started: kept until it ends
    (updating)."""
    if job:
        with _behind_lock:
            _update_jobs.add(job)


def updating():
    """The containers an update is at work on or waiting its turn for,
    {(name, instance)}: an Update's own job, or a rebuild one started
    (update_began). A row whose file was moved to the newer image as its
    Update was pressed has nothing behind any more while the pull runs, and
    this is what keeps it among the ones with an update until that ends."""
    if devapp.queue is None:
        return set()
    out, live = set(), set()
    for j in devapp.queue.jobs_for(type="compose", active=True, n=200):
        sp = j.get("spec") or {}
        live.add(j["id"])
        if sp.get("action") == "update" or j["id"] in _update_jobs:
            out.add((sp.get("project", ""), sp.get("instance") or devapp.MAIN))
    with _behind_lock:
        _update_jobs.intersection_update(live)
    return out


def repin(name):
    """The first half of Update on a row whose image moves (moves): its
    compose file's image lines moved to the entry's, or to the digest the
    registry serves now, the rest of the file as it was. {} where nothing
    moved or it is written and the pull is still to run, {"done": ...}
    where its service wrote and rebuilt it itself, {"error"} where the file
    was refused. An image taken from the registry is kept on the
    container's own record (taken_of), and one moved to its entry's leaves
    it."""
    import packformat
    import services
    plan = moves(name)
    if not plan:
        return {}
    moved = {ref: m["to"] for ref, m in plan.items()}
    if devapp.owner_of(name, devapp.MAIN) == devapp.SYSTEM:
        nid = devapp._instance_node(name, devapp.MAIN) or ""
        r = services.update(services.container_names(nid).get(name, ""), nid)
        if not r.get("error"):
            update_began(r.get("job"))
        return r if r.get("error") else {"done": r}
    r = update_container(name, packformat.compose_repinned(_compose_of(name), moved), devapp.read_env(name, devapp.MAIN))
    if r.get("error"):
        return {"error": r["error"]}
    snap = app_of(name)
    if snap:
        was = taken_of(snap)
        took = dict(was)
        for m in plan.values():
            parts = packformat.image_parts(m["to"])
            if m["from"] == REGISTRY:
                took[parts["name"]] = {"tag": parts["tag"], "digest": parts["digest"]}
            else:
                took.pop(parts["name"], None)
        if took != was:
            keep_app(name, {k: v for k, v in snap.items() if k != "taken"} | ({"taken": took} if took else {}))
    return {}


def _compose_of(name):
    try:
        return (devapp.containers_dir(name) / "docker-compose.yml").read_text(encoding="utf-8", errors="replace")
    except OSError:
        return ""


def overview_names():
    """Every name the store knows: what an endpoint checks a request against."""
    return set(devapp._load())


def update_container(name, compose_text, env_text):
    """Change what a container is, after it exists.
    (Validation runs against the container's own node; see the on_node in
    the body.)

    Ports move, a volume is added, an image is pinned: a compose file written
    here is edited far more often than it is created, and without this the only
    way to change one was to remove it and write it again from memory.

    The old file is kept until the new one parses. A compose file that will not
    read is not a state to leave a container in, and the operator is looking at
    the text that caused it.
    """
    if not devapp.is_file_source(name):
        return {"error": f"{name} is not a container written here"}
    if not (compose_text or "").strip():
        return {"error": "a compose file is needed"}
    if len(compose_text) > COMPOSE_MAX:
        return {"error": f"that compose file is over {COMPOSE_MAX // 1000}kB"}
    f = devapp.containers_dir(name) / "docker-compose.yml"
    try:
        was = f.read_text(encoding="utf-8")
    except OSError:
        was = ""
    try:
        f.write_text(compose_text, encoding="utf-8")
    except OSError as e:
        return {"error": f"could not write it: {e}"}
    with devapp.on_node(devapp._instance_node(name, devapp.MAIN)):
        r = devapp._run(devapp._compose(name, devapp.MAIN, "config", "-q"), timeout=30)
    why = "" if r["code"] != 0 else build_refusal(name, compose_text, env_text)
    if r["code"] != 0 or why:
        with contextlib.suppress(OSError):
            f.write_text(was, encoding="utf-8")
        return {"error": why or ("compose will not read that:\n" + r["out"]).strip()[-600:]}
    devapp.write_env(name, env_text or "", devapp.MAIN)
    devapp._bump()
    return {"ok": True, "project": name, "instance": devapp.MAIN,
            "note": "rebuild it to bring the change up"}


# A private key inline in a compose file (the nginx tab's tls_key configs)
# is for the node, never for a text box: the editor's copy shows a line in
# its place. Matched on the config's name and its content block.
_KEY_BLOCK = re.compile(r"^(  tls_key[^\n]*:\n    content: \|\n)(?:      [^\n]*\n)+", re.M)


def redact_keys(compose):
    return _KEY_BLOCK.sub(r"\g<1>      (the private key: kept on the controller, never shown)\n", compose or "")


def rename_container(name, new, instance=None):
    """A container under a new name, while it is down
    (the name is editable in the Edit dialog once the container is
    down, and a project's container is named whatever its owner wants, not
    after the project). `name` is a written container's, or with `instance`
    the project a project's container is made from. The name is its compose
    project, its data directory and its volumes' prefix, so the node
    carries those under a job (relocate.rename_job) and the records follow
    when it has."""
    import relocate
    project, inst = (name, devapp.MAIN) if instance is None else (name, instance)
    if instance is None and not devapp.is_file_source(name):
        return {"error": f"{name} is not a container written here"}
    if inst not in (devapp._load().get(project) or {}):
        return {"error": f"{project} has no container {inst}"}
    old = devapp._pname(project, inst)
    slug = devapp._slug(new) or ""
    if not slug:
        return {"error": "a name needs a letter or digit in it"}
    if slug == old:
        return {"ok": True, "same": True}
    # Free: no written container's key, and no other instance answering to it.
    if slug in devapp._load() and slug != project:
        why = name_free(slug)
    else:
        why = next((f"{slug} is already {p}'s container on the Containers page: pick another name"
                    for p, insts in devapp._load().items() for i in insts
                    if (p, i) != (project, inst) and devapp._pname(p, i) == slug), "")
    if why:
        return {"error": why}
    if devapp.owner_of(project, inst) == devapp.SYSTEM:
        return {"error": f"{old} is AerieOS's own, named for its node"}
    import devactions
    if devactions._active_job(project, inst):
        return {"error": "a job is running on it: wait for it, or Stop it, then rename it"}
    if devapp._read_rec(project, inst).get("renaming"):
        return {"error": "it is already being renamed"}
    with devapp.on_node(devapp._instance_node(project, inst)):
        up = [c for c in devapp.containers().get("containers") or [] if c.get("project") == old]
    if up:
        return {"error": f"{old} is up ({len(up)} container{'s' if len(up) != 1 else ''}): take it down first, "
                         "since the name is its compose space and its volumes' prefix"}
    return relocate.rename_job(project, slug, instance)


def read_container(name):
    """What was written, for the editor to open on, and whether it is
    AerieOS's own: the editor opened while the page's list was put away has
    no row to read that from."""
    try:
        compose = (devapp.containers_dir(name) / "docker-compose.yml").read_text(
            encoding="utf-8", errors="replace")
    except OSError:
        compose = ""
    env = devapp.read_env(name, devapp.MAIN)
    return {"compose": redact_keys(compose), "env": env,
            "managed": devapp.owner_of(name, devapp.MAIN) == devapp.SYSTEM,
            # ...and the app it was made from, read back for its panel.
            "app": app_view(name, env)}


def listed_owner(c):
    """The project a container from containers() belongs to, or "".

    One of ours belongs where its instance does. Any other belongs where the
    operator put it on its row, kept by name on its node, so the same
    container recreated under its name keeps its project."""
    if c.get("ours"):
        row = devapp.row_named(c.get("project") or "")
        return devapp.owner_of(*row) if row else ""
    return (devapp._owners().get(devapp._node_here()) or {}).get(c.get("name") or "", "")


def owner_named(name):
    """Which project a container on the node the current block addresses
    belongs to, by its name now: "" for none or for no such container."""
    c = _known_container(name)
    return listed_owner(c) if c else ""


def set_container_owner(name, owner):
    """Which project a container AerieOS did not start belongs to, on the
    node the current block addresses; "" for none. Only a container the
    daemon reports now, looked up again as every executing surface here is."""
    c = _known_container(name)
    if not c:
        return {"error": f"no container called {name} on this daemon now"}
    if c.get("ours"):
        return {"error": f"{c.get('name')} is part of {c.get('project')}: its "
                         "space is set on that row"}
    owner = str(owner or "").strip()[:100]
    if owner == devapp.SYSTEM:
        return {"error": f"{devapp.SYSTEM} is AerieOS's own: the deployment that writes a "
                         "container sets it, and no picker does"}
    node = devapp._node_here()
    if owner:
        # Only to a project that works on this node: given to one elsewhere
        # it would be out of reach of that project's sessions.
        why, own = devapp.on_project_node(owner, node)
        if why:
            return {"error": why}
        # ...and under a name nothing else of the project's answers to:
        # a container's name is what a session asks for
        # (aerie devapp log NAME), and one that is some instance's compose
        # name, or a stranger already given to this project on another
        # node, would make that ask mean two things. Renamed first.
        cname = c.get("name") or ""
        row = devapp.row_named(cname)
        if row:
            return {"error": f"{cname} is the name of {devapp.owner_of(*row) or row[0]}'s container: "
                             "rename this one before putting it under a space"}
        for nid, held in devapp._owners().items():
            if nid != node and held.get(cname) == owner:
                return {"error": f"{owner} already has a container called {cname} on "
                                 f"{devapp.node_name(nid)}: rename this one first, so a session's ask means one thing"}
    with devapp._lock:
        d = devapp._owners()
        held = d.setdefault(node, {})
        if owner:
            held[c.get("name")] = owner
        else:
            held.pop(c.get("name"), None)
            if not held:
                d.pop(node, None)
        devapp.write_json(devapp.OWNERS, d)
    devapp._bump()
    return {"ok": True, "owner": owner}


# ---- the Docker tab's verbs, one call from the dashboard -----------------------

def not_ours(what, sess=""):
    """The refusal for a container that does not belong to the caller's
    project. The owner is not named: to a session that would be another
    project's name, which is the thing it may not read."""
    return (f"{what} does not belong to {sess}: a session reaches its own space's "
            "containers, and an administrator sets which space each belongs to on "
            "the Containers page" if sess else
            f"{what} does not belong to one of your spaces: an administrator sets "
            "which space each container belongs to on the Containers page")


def _answer(r):
    return r, (400 if r.get("error") else 200)


def session_verb(sess, me, act, name, req, read_only=False):
    """A SESSION's word on one container that belongs to its project:
    on its project's nodes, its log when it asks, since
    that is reading it, and start, stop or restart as the project's Run its
    container setting allows. (payload, status)."""
    # Looked for on each of the project's nodes, primary first: its
    # containers live on any of them, and asking the primary
    # alone refused the project's own dev instance on its second
    # node as not its own.
    # ...and on every node it hosts its containers on, and the
    # node each of its instances was put on: devapp.container_nodes.
    c, owner, nid = None, "", devapp.project_daemon(sess)
    where = devapp.container_nodes(sess) or [nid]
    for cand in where:
        with devapp.on_node(cand or None):
            c, owner = owned_container(name)
        if c:
            nid = cand
            break
    # ...or a service of one of the project's own instances, by the name its
    # compose file gives it: `aerie devapp log worker` for the container named
    # clatter-detector-worker-1 was refused as not the project's (report #97).
    # Only a container that is the project's, so a name another project's
    # service shares reaches nothing of theirs.
    if owner != sess:
        for cand in where:
            with devapp.on_node(cand or None):
                got = [x for x in devapp.containers().get("containers") or []
                       if x.get("service") == name and listed_owner(x) == sess]
            if len(got) > 1:
                return {"error": f"{name} is a service of more than one of {sess}'s instances: "
                                 f"name the container, one of {', '.join(x['name'] for x in got)}"}, 400
            if got:
                c, owner, nid, name = got[0], sess, cand, got[0]["name"]
                break
    # A stranger's container and a missing one answer alike; one of the
    # project's own with nothing running under it is said as that.
    if owner != sess:
        # An instance's name rather than a container's: its containers are
        # named, so the next command can be the right one.
        row = devapp.row_named(name)
        if row and devapp.owner_of(*row) == sess:
            pn = devapp.pname(*row)
            with devapp.on_node(devapp.instance_node(*row) or None):
                theirs = [x["name"] for x in devapp.containers().get("containers") or [] if x.get("project") == pn]
            if theirs:
                return {"error": f"{name} is an instance, not a container: its containers are "
                                 f"{', '.join(theirs)}; aerie devapp log takes one of them"}, 400
            return {"error": f"{name} has no containers on its node now: aerie devapp says "
                             "whether it is built and up"}, 400
        return {"error": not_ours(name, sess)}, 403
    if act == "logs":
        with devapp.on_node(nid or None):
            return container_logs(name), 200
    if read_only:
        return {"error": f"{sess} is read-only from here: its log is readable, and starting or "
                         f"stopping it is a session on {sess}'s"}, 403
    if act not in ("start", "stop", "restart", *BOOT_CTL):
        return {"error": f"a session starts, stops or restarts a container, sets whether it "
                         f"starts on boot, or reads its log, not {act!r}"}, 400
    mode = dial(sess)
    if mode == "deny":
        return {"error": devapp.RUN_DENIED}, 403
    if mode == "ask":
        acct = users.account_of(me) or {}
        return _answer(ask_rebuild(
            field(req, "why"), sess, "", c["name"],
            asker_uid=str(acct.get("uid") or ""),
            asker_name=str(acct.get("name") or ""),
            asker_admin=users.is_admin(acct), ctl=act, node=nid))
    with devapp.on_node(nid or None):
        return _answer(container_ctl(name, act))


def admin_verb(act, name, nid, under):
    """An administrator's word on one container on node `nid`: which project
    it belongs to (`under`, one the server has checked, or none), its log,
    or start, stop and restart. Every docker call is addressed at that
    node's daemon, the way the manager's own listing is. (payload,
    status)."""
    with devapp.on_node(nid or None):
        if act == "owner":
            r = set_container_owner(name, under)
            # Whose it is also decides whose sessions may reach it.
            if not r.get("error"):
                net_nudge()
            return _answer(r)
        if act == "logs":
            return container_logs(name), 200
        if act in LAN_CTL:
            return _answer(container_lan(name, nid, act == "lan-on"))
        # The two prunes the Images and volumes section offers:
        # `name` is which, images or volumes, and nothing is named.
        if act == "prune":
            if name not in devapp.PRUNES:
                return {"error": "prune images, volumes, unused or cache"}, 400
            return _answer(devapp.prune(name))
        return _answer(container_ctl(name, act))


def images_view(nid):
    """The daemon's images and volumes on node `nid`, as
    devapp.images_view reads them, under that node's address."""
    with devapp.on_node(nid or None):
        return {"node": nid, **devapp.images_view()}


def tab_verb(act, name, req, seen):
    """A container from a compose file written on the Containers page, with no
    project behind it: read or save one, or create one. `seen()` is the
    projects this account sees. (payload, status)."""
    if act == "read":
        if name not in overview_names():
            return {"error": f"no container {name}"}, 400
        return read_container(name), 200
    if act == "save":
        if name not in overview_names():
            return {"error": f"no container {name}"}, 400
        # Not one of AerieOS's own (System's, the nginx tab's today): its
        # file is written from that tab, and the editor's copy has the
        # private key redacted (read_container), so saving that copy would
        # write the redaction over the key. The tab's own Save goes
        # through update_container directly.
        if devapp.owner_of(name, devapp.MAIN) == devapp.SYSTEM:
            return {"error": f"{name} is AerieOS's own, written from the nginx page: change it there"}, 403
        compose, env = req.get("compose") or "", req.get("env") or ""
        # Made from an app: its panel's values make the
        # environment, the file stays the one it was made with, or the
        # Library's newer one when Configure takes it; edited by hand, it
        # leaves the app and is saved as written.
        snap, made = app_of(name), {}
        if snap and not req.get("by_hand"):
            import nasapps
            kept = nasapps.env_values(devapp.read_env(name, devapp.MAIN))
            a = next((x for x in nasapps.catalog() if x["id"] == snap["id"]), None) if req.get("newer") else snap
            if not a:
                return {"error": f"{snap.get('name') or snap['id']} is not in the Library any more: its newer definition cannot be taken"}, 400
            made = app_made(req, {**a, "compose": a.get("compose") or _compose_of(name)}, devapp._instance_node(name, devapp.MAIN), kept, name)
            if made.get("error"):
                return made, 400
            compose, env = made["compose"], made["env"]
            # The newer definition does not put back an older image than
            # one this container took from the registry itself.
            if req.get("newer"):
                compose, took = held_images(name, compose)
                if took:
                    made["app"] = {**made["app"], "taken": took}
        r = update_container(name, compose, env)
        if snap and not r.get("error") and (req.get("by_hand") or req.get("newer")):
            keep_app(name, None if req.get("by_hand") else made.get("app"))
        # A router it no longer uses lets go of its key.
        if snap and not r.get("error") and not req.get("by_hand"):
            import router
            router.drop_container(name, keep=made.get("routers") or ())
        # ...and a new name with it, while it is down (rename_container):
        # the file is saved first, so what was typed is kept either way.
        new = field(req, "rename")
        if not r.get("error") and new and devapp._slug(new) != name:
            r = rename_container(name, new) | ({"saved": True} if not r.get("error") else {})
        return _answer(r)
    if act != "create":
        return {"error": f"unknown action: {act}"}, 400
    # A name that is also a project would collide in the store, which is
    # keyed by one namespace for both kinds, and the collision is on the
    # SLUG, not the typing. `myapp` is not the project `MyApp`
    # by string comparison and is exactly it by the time _pname has run:
    # same compose project name, same env file, same data directory, with
    # nothing anywhere saying the two had met.
    mine = seen()
    clash = next((p for p in mine if devapp._slug(p) == devapp._slug(name)), "")
    if name and clash:
        return {"error": f"that is the space {clash}: a "
                         f"container written here needs a name "
                         f"of its own"}, 400
    # The project it belongs to, when one is picked: only a project this
    # account can see, or none.
    under = field(req, "owner")
    if under and under not in mine:
        return {"error": f"not a space: {under}"}, 400
    # From an app the Library holds: its panel's values make
    # the environment and its compose file is the catalog's, never the page's.
    compose, env, app = req.get("compose") or "", req.get("env") or "", None
    if field(req, "app"):
        import nasapps
        a = next((x for x in nasapps.catalog() if x["id"] == field(req, "app")), None)
        if not a:
            return {"error": f"no app called {field(req, 'app')} in the Library"}, 400
        # A name already taken is refused before a router makes it a key:
        # its key is the container that has the name. Said to the person on
        # the panel, which offers a free one: another of the same app is a
        # container of its own under a name of its own.
        with devapp._lock:
            taken = name_free(devapp._slug(name)) if devapp._slug(name) else ""
        if taken:
            return {"error": f"{devapp._slug(name)} is another container's name: give this {a.get('name') or 'one'} a name of its own"}, 400
        made = app_made(req, a, field(req, "node"), name=name)
        if made.get("error"):
            return made, 400
        compose, env, app = made["compose"], made["env"], made["app"]
    r = create_container(name, compose, env, field(req, "node"), under, app=app)
    # Refused after a router made it a key: the key goes again.
    if r.get("error") and app:
        import router
        router.drop_container(devapp._slug(name))
    # Made for a project: its sessions may reach it.
    if not r.get("error") and under:
        net_nudge()
    return _answer(r)


def stats_view(nid, seen):
    """What the containers on `nid`'s daemon are using now, by
    name: the page asks for it beside the list, never inside it. `seen` as
    manager_view takes it: an administrator reads every container, anybody
    else the containers of the instances of their projects."""
    import contextlib
    with contextlib.ExitStack() as ctx:
        ctx.enter_context(devapp.read_scope())
        if nid:
            ctx.enter_context(devapp.on_node(nid))
        got = devapp.stats()
    if seen is not None:
        mine = {devapp._pname(p, i) for p, insts in devapp._load().items() if p in seen for i in insts}
        got = {"error": got.get("error", ""),
               "stats": {n: v for n, v in (got.get("stats") or {}).items()
                         if any(n == pn or n.startswith(pn + "-") or n.startswith(pn + "_") for pn in mine)}}
    # Each container's last hour, where its node's agent samples it:
    # the containers this account sees and no others.
    return {"node": nid, **got, "spark": ctr_spark(nid, set(got.get("stats") or {})) if nid and ctr_spark else {}}


def manager_view(nid, seen):
    """The Docker manager's whole page in one answer: every instance bound
    to the node, and every container on that node's daemon that is not one
    of them. `seen` is None for an administrator, or the projects whose
    instances and containers this account may see: a node is shared, and
    anything else on it is another project's work, or nobody's.
    """
    # Refresh is the retry: drop the memoised availability first, so a
    # daemon wired up thirty seconds ago is noticed by pressing the
    # button rather than by waiting for the memo to lapse.
    devapp.forget_available()
    got = devapp.overview(nid or None)
    # A copy or move under way, or why the last one did not happen
    # (relocate.py): the row's line while the jobs pass it between nodes.
    import imagecheck
    import nginxproxy
    import relocate
    got["images_at"] = imagecheck.last_at()
    # A node whose ports stay on it: a row still publishing on every address
    # (made before the node said so) says so, with what puts it right.
    got["ports_local"] = bool(ports_local and got.get("node") and ports_local(got["node"]))
    # ...and the ports nginx routes to there, so a row whose port only nginx
    # reaches can say when nothing routes to it yet: the first-time trap of
    # a container moved to a VPS that then answers nowhere (11 Oct).
    got["nginx_ports"] = sorted({int(r.get("port") or 0) for r in (nginxproxy.record(got["node"]).get("routes") or [])}
                                if got["ports_local"] else set())
    # ...and the node's nginx as a row would route through it: whether
    # it is deployed, the certificates it holds (by the domain each is filed
    # under) and the ports its routes already point at, whatever the node's
    # port setting.
    nrec = nginxproxy.record(got["node"]) if got.get("node") else {}
    with timing.timed("docker:nginx"):
        deployed = bool(got.get("node")) and nginxproxy.deployed(devapp, got["node"])
    got["nginx"] = {"deployed": deployed,
                    "certs": sorted(k for k, v in (nrec.get("certs") or {}).items() if (v or {}).get("set")),
                    "routed": sorted({int(r.get("port") or 0) for r in (nrec.get("routes") or [])}),
                    # ...and each route whole, so a row can say the address
                    # nginx answers for its port at.
                    "routes": [{"host": r.get("host") or "*", "path": r.get("path") or "/",
                                "port": int(r.get("port") or 0), "tls": bool(r.get("tls"))}
                               for r in (nrec.get("routes") or [])]}
    # Which of AerieOS's own each System row is: its Configure
    # opens that one's page. The scanners are a compose job of their own on
    # the node, never an instance, so their containers are put under
    # System here by their compose project's name.
    import nasapps
    import services
    ours = services.container_names(got["node"]) if got.get("node") else {}
    # The Library's apps, read once for the rows made from one.
    kept = nasapps._all()
    for c in got.get("containers") or []:
        if c.get("project") and ours.get(c["project"]) == "scanners":
            c["owner"], c["system"] = devapp.SYSTEM, "scanners"
    # Each part timed by name (the request's trace): which of them a slow
    # read waited on is then read off the trace, not guessed.
    with timing.timed("docker:rows"):
        # The rows an update is at work on: each stays one with an update
        # until its job has ended, though its file names the newer image
        # from the press.
        at_work = updating()
        for i in got.get("instances") or []:
            i["updating"] = (i.get("project", ""), i.get("instance") or devapp.MAIN) in at_work
            if i.get("owner") == devapp.SYSTEM:
                i["system"] = ours.get(i.get("project", ""), "")
            i["relocating"] = relocate.view(i.get("project", ""), i.get("instance", ""))
            # Why a row publishes on every address of a node whose ports stay
            # on it: 0.0.0.0 in its compose file, by name or through a
            # variable defaulting to it, wins over the daemon's loopback default,
            # and a down row with such a file will do the same when it comes up.
            if got["ports_local"]:
                i["open_from"] = devapp.every_address(i.get("project", ""), i.get("instance", "") or devapp.MAIN)
            # A node's nginx behind the newest line says so on its row, with
            # Update; "" for every other row.
            if i.get("owner") == devapp.SYSTEM:
                i["nginx_to"] = nginxproxy.behind_named(i.get("project", ""))
                # ...and another of AerieOS's own whose entry names another
                # image than its file runs, with Update as on every row.
                i["images_behind"] = [move_said(m) for m in moves(i.get("project", ""), kept).values()]
            # ...and any other's registry images behind what the registry serves
            # (imagecheck): the row says which, with Update.
            # AerieOS's own image is said by the digest its release's signed
            # list names, and a tag that serves another image than the newest
            # signed release names is said in a line of its own.
            # A container made from an app says each image its Update would
            # move, and which it would take: the catalog's pin, or the newer
            # image its registry serves for the same tag (moves).
            else:
                checked = imagecheck.of(i.get("name", ""))
                moved = moves(i.get("project", ""), kept) if (i.get("instance") or devapp.MAIN) == devapp.MAIN else {}
                i["images_behind"] = [b["image"] + (f" ({b['signed']})" if b.get("signed") else "") for b in checked.get("behind") or []
                                      if b["image"] not in moved] + [move_said(m) for m in moved.values()]
                i["images_said"] = [str(s) for s in checked.get("said") or []]
    if seen is not None:
        was = len(got.get("instances") or []) + len(got.get("containers") or [])
        got["instances"] = [i for i in got.get("instances") or []
                            if i.get("owner") in seen]
        got["containers"] = [c for c in got.get("containers") or []
                             if c.get("owner") in seen]
        # Whether anything was left out, and nothing about what: an
        # empty page then says the daemon holds what this account may not
        # read, rather than that the daemon is empty.
        got["unseen"] = was > len(got["instances"]) + len(got["containers"])
        # The branches go with them: the Build from picker is an
        # administrator's.
        got["refs"] = {}
        got["overrides"] = {}
        return got
    # The branches each listed project could be built from. Here
    # rather than per row: they come from one `for-each-ref` per
    # project, and the picker needs them before anybody presses.
    with timing.timed("docker:refs"):
        got["refs"] = {p: devapp.refs_of(p)
                       for p in {i["project"] for i in got.get("instances") or []}
                       if not devapp.is_file_source(p)}
    # ...and the compose files each could lay over an instance (its
    # Override picker), from the same walk Send's list comes from.
    with timing.timed("docker:overrides"):
        got["overrides"] = {p: devapp.override_files(p)
                            for p in {i["project"] for i in got.get("instances") or []}
                            if not devapp.is_file_source(p)}
    return got
