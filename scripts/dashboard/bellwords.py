"""What a row of the bell says, in words, off the page: its title and its
line, what an ask asks for, which trouble a row is about whatever its key
says of the moment, and where it leads. The messages sent elsewhere
(reach.py) and the history (troubles.py) both read it, in the page's own
words (page-bell.js attRow and askTag); unit/test_bellwords.py holds every
kind the page draws to a word here.

`label` is a space's name as a person reads it (registry.label). Pure: a
row in, words out.
"""


def _n(n, word):
    return f"{n} {word}{'' if n == 1 else 's'}"


def _room(a):
    said = [f"{x['what']} has been {x['used_pct']}% used for ten minutes" if x.get("used_pct") is not None
            else f"{x.get('what', 'a disk')} has {x.get('free_gb')} GB free of {x.get('total_gb')} GB"
            for x in a.get("short") or [] if isinstance(x, dict)]
    if a.get("mem") is not None:
        said.append(f"its memory has been {a['mem']}% used for ten minutes")
    return "; ".join(said)


_DISK = {"failing": "A disk is failing", "hot": "A disk runs hot", "pool": "A pool is not online", "array": "An array disk is gone",
         "untaken": "The array has no parity yet", "stick": "The stick is running out of room",
         "root": "The system's own root is damaged", "locked": "A pool is locked", "parity": "The array's parity was checked"}
_MACHINE = {"battery": "On the UPS battery", "low": "The UPS battery is low", "replace": "The UPS battery needs replacing",
            "silent": "The UPS does not answer", "security": "Security updates waiting", "reboot": "A restart is needed"}


def row(a, label=str):
    """One row about a node, a space or this install: (title, line)."""
    k, node, proj = a.get("kind"), a.get("node") or a.get("node_name") or "", a.get("project") or ""
    space, tag, why = label(proj) if proj else "a space", a.get("tag") or "", a.get("why") or ""
    said, what = a.get("said") or "", a.get("what") or ""
    if k in ("toolchain", "agents"):
        tools = a.get("tools") or []
        return (f"{_n(len(tools), 'coding agent update' if k == 'agents' else 'toolchain update')} on {node}",
                ", ".join(t.get("label", "") for t in tools))
    if k == "agent":
        return (f"{node}'s agent is out of window" if a.get("window") else f"Agent update on {node}",
                f"runs agent {a.get('from', '')} and this controller ships {a.get('to', '')}")
    if k == "bundle-refused":
        return f"{node} refused this controller's bundle", why or "it is not signed by a key that node trusts"
    if k == "held":
        return f"A session in {space} stopped for the update", f"{said or 'a coding agent'}, on {node}"
    if k == "unguarded":
        return (f"A session in {space} is working without its guards",
                f"{a['who'] + chr(39) + 's' if a.get('who') else 'a'} {a.get('agent') or 'coding agent'} session on {node}: "
                "nothing AerieOS refuses is refused there")
    if k == "relocate":
        return f"Copying or moving {a.get('name', '')} did not happen", why
    if k == "release-sign":
        return (f"{tag}'s list of files in {space} is not signed" if a.get("sealing")
                else f"{tag}'s APK in {space} is not signed" if a.get("bad")
                else f"{space}'s next release cannot be signed"), why
    if k == "release-files":
        n = len(a.get("files") or [])
        return f"{tag} of {space} is missing {_n(n, 'file') if n else 'its files'}", why
    if k == "git-unlinked":
        return f"{space} has no git access", why
    if k == "project-leftover":
        return f"{space} can be deleted", why
    if k == "schedule":
        return f"{a.get('name') or 'A schedule'}: {'its run did not work' if a.get('bad') else 'a run was skipped'}", why
    if k == "deploy":
        return f"{a.get('env') or 'An environment'} in {label(a['space']) if a.get('space') else space} is not healthy", why
    if k == "image":
        cs = a.get("containers") or []
        return f"{_n(len(cs), 'container update')} on {node}", ", ".join(c.get("name", "") for c in cs)
    if k == "room":
        return f"{node} is running short of room", _room(a)
    if k == "disk":
        return f"{_DISK.get(what, 'Storage')} on {node}", said
    if k in ("power", "host"):
        return f"{_MACHINE.get(what, 'This controller')} on {node}", said
    if k == "backup":
        return f"{'A backup failed' if what == 'failed' else 'A backup is overdue'} on {node}", said
    if k == "pack":
        return (f"{a.get('name', '')} is switched off" if a.get("unfit") else f"The catalog withdrew {a.get('name', '')}"), said
    if k == "move":
        return "A move's landing was cut midway", why
    if k == "update-back":
        return (f"AerieOS {a['version']} did not come up" if a.get("version") else "An update did not come up"), said
    if k == "release":
        runs = f"this install runs {a.get('from') or 'an unstamped build'}"
        return ((f"A restart finishes the update to AerieOS {a.get('to', '')}", runs + " until it restarts") if a.get("waits")
                else (f"AerieOS {a.get('to', '')} is out", runs))
    if k == "image-signed":
        return (f"The registry's AerieOS {a.get('version', '')} is not its signed image",
                "pull the release's own image by its digest")
    if k == "two-factor":
        # Where to do it, since a message sent elsewhere has no page under it.
        return ("A role of yours requires two-factor sign-in" if a.get("required") else "Turn on two-factor sign-in",
                "on your Profile, Two-factor sign-in: an authenticator app or a passkey"
                + (", before your next sign-in reaches anything else" if a.get("required") else ", so a password alone does not sign in as you"))
    if k == "token-read":
        return (f"A sign-in on {node} was read",
                f"{a.get('comm') or 'a process'} opened it: treat it as copied and end it at the provider")
    if k == "node-refused":
        return f"{node}'s agent is turned away", f"{why or 'its credential'}: enroll it again from the Nodes page"
    if k == "token-reuse":
        return (f"{node} looks like a restored or copied machine",
                "it presented a token it had already replaced, so every token of it is revoked: "
                "Enroll script on its row if you restored it, and treat its disk as copied if you did not")
    if k == "acme":
        return f"{'no certificate' if a.get('bad') else 'a certificate'} for {a.get('host', '')} on {node}", why
    if k == "scan":
        return f"{'Scan failed' if what == 'failed' else 'Scanner update'} on {node}", said
    if k == "nginx":
        return f"nginx update on {node}", f"runs {a.get('from', '')} and {a.get('to', '')} is out"
    if k == "ci":
        return f"CI failing in {space}", a.get("text", "")
    if k == "sync":
        return f"Changed in two places: {space}", f"{a.get('path', '')}, kept as {a.get('kept_as', '')}"
    return str(k or "attention"), why or a.get("text") or said


def ask(a, label=str):
    """What an ask asks for, in one line."""
    k, proj, node = a.get("kind") or "phone", a.get("project") or "", a.get("node_name") or ""
    space, tag = label(proj) if proj else "a space", a.get("tag") or ""
    cmd = " ".join(str(c) for c in a.get("cmd") or [])
    if k == "root":
        return f"root on {node or 'a node'}"
    if k == "rebuild":
        return f"{cmd[:60] or 'a rebuild'} in {space}"
    if k == "container":
        return f"container {a.get('name') or ''} on {node or 'the default node'}"
    if k == "tests":
        return f"run the tests of {space} on {node or 'its test node'}"
    if k == "pack":
        return f"install {a.get('name') or 'a tool'} on {node or 'its node'}"
    if k == "schedule":
        return f"{a.get('words') or 'a schedule'}, {a.get('said') or 'an action'} in {space}" + (f" on {node}" if node else "")
    if k == "deploy":
        back = (a.get("cmd") or ["", ""])[1:2] == ["rollback"]
        return (f"{'roll back' if back else 'deploy to'} {a.get('env') or 'an environment'} in {space}"
                + (", production" if a.get("production") else ""))
    return {"sign": f"sign a build of {space}", "sign-key": f"a signing key change in {space}", "release": f"release {space} {tag}".rstrip(),
            "release-edit": f"edit the {tag} release of {space}", "release-sign": f"sign the release APKs of {space} again",
            "release-remove": f"remove files from the {tag} release of {space}",
            "release-withdraw": f"withdraw the {tag} release of {space} and its tag",
            "push": f"a push from {space} that looks sensitive", "vm": f"a VM in {space}",
            "phone": f"the phone on {node or 'a node'}"}.get(k, "a session")


# What happened once and is never "over": a sign-in was read, a machine was
# copied, a container was not moved.
EVENTS = ("token-read", "token-reuse", "relocate", "update-back", "acme")
# Troubles whose row can be put away and stands under To do: written down as
# what broke all the same.
_ALSO = ("room", "bundle-refused", "image-signed", "update-back", "node-refused")


def trouble(a):
    """Whether a row is something that broke, and not an update that waits:
    what the history keeps."""
    k = a.get("kind")
    if k in ("two-factor", "toolchain", "agents", "image", "nginx", "release", "project-leftover", "host"):
        return False
    return bool(a.get("active") or a.get("bad") or a.get("in") == "needs" or k in _ALSO or k in ("ci", "sync"))


def same(a):
    """Which trouble a row is about, whatever its key says of the moment: a
    row's key holds the version, the run or the temperature it was said for,
    so that one put away comes back when that moves; a schedule that fails
    at every run is one trouble all the same, and so is a disk that gets
    hotter. An event is each its own."""
    k, what = a.get("kind") or "", a.get("what") or ""
    key = str(a.get("key") or "") or f"{k}:{a.get('id') or a.get('node') or a.get('project') or a.get('path') or ''}"
    if k in EVENTS:
        return key
    if k == "room":
        return f"room:{a.get('id')}"
    key = key.split("@")[0]
    if (k, what) in (("disk", "hot"), ("disk", "stick"), ("disk", "pool"), ("backup", "failed"), ("backup", "stale"), ("scan", "failed")):
        key = key.rsplit(":", 1)[0]
    return key


def go(a):
    """Where a row leads, for the history's own press: {to, id}, or None
    where there is no page for it. The page turns `to` into the one press
    the bell's row has (page-notices.js NOTICE_GO)."""
    k, what, nid = a.get("kind"), a.get("what") or "", str(a.get("id") or "")
    if k in ("backup", "room"):
        return {"to": "storage", "id": nid}
    if k == "disk":
        machine = {"untaken": "adopted", "stick": "stick", "root": "updates"}.get(what)
        return {"to": "machine", "id": machine} if machine else {"to": "storage", "id": nid}
    if k == "power":
        return {"to": "machine", "id": "power"}
    if k in ("agent", "node-refused", "token-reuse", "bundle-refused"):
        return {"to": "node", "id": nid}
    if k in ("toolchain", "agents", "token-read"):
        return {"to": "library", "id": nid}
    if k == "image":
        return {"to": "containers", "id": nid}
    if k == "relocate":
        return {"to": "containers", "id": str(a.get("node_id") or "")}
    if k in ("nginx", "acme"):
        return {"to": "nginx", "id": str(a.get("nid") or nid)}
    if k in ("held", "unguarded", "sync"):
        return {"to": "space", "id": str(a.get("project") or "")}
    if k == "ci":
        return {"to": "git", "id": str(a.get("project") or "")}
    if k in ("release-sign", "release-files"):
        return {"to": "signing", "id": str(a.get("project") or "")}
    if k == "git-unlinked":
        return {"to": "space-settings", "id": str(a.get("project") or "")}
    if k == "deploy":
        return {"to": "kubernetes", "id": str(a.get("repo") or a.get("space") or "")}
    if k == "schedule":
        return {"to": "job", "id": str(a["job"])} if a.get("job") else {"to": "schedules", "id": ""}
    if k == "scan":
        return {"to": "job", "id": str(a["job"])} if a.get("job") else {"to": "scanners", "id": ""}
    if k == "pack":
        return {"to": "installed", "id": ""}
    if k == "move":
        return {"to": "settings", "id": ""}
    if k in ("release", "update-back", "host"):
        return {"to": "machine", "id": "updates"}
    if k == "two-factor":
        return {"to": "two-factor", "id": ""}
    return None
