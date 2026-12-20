"""State 48 to 49: an AMD card is no longer given to a container, and a Mac
is no longer a node.

A container's GPU setting is the NVIDIA card through the container toolkit
or nothing. A container set to "amd" (its render devices under /dev/dri)
has that setting taken off its record, so its settings and its row say no
GPU, which is what its next build is given; it runs as before until that
build.

A node is a Linux machine. A node whose agent last said it runs macOS is
left on its row, as it is, and named, so a person removes it on the Nodes
page and takes the agent off the Mac with the provisioner it was enrolled
by; the controller sends it no agent that runs there.

Both are said to every administrator, on the Notifications page. It runs
once, as the state moves; run again it finds no AMD setting left and names
no Mac a second time. Never edited once shipped (stateversion.py).
"""
import json
import re
import sqlite3
import time
from pathlib import Path


def _read(path):
    try:
        return json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def _write(path, doc):
    tmp = Path(path).with_name(Path(path).name + ".new")
    tmp.write_text(json.dumps(doc, indent=2), encoding="utf-8")
    tmp.replace(path)


def _tell(state, text):
    """One row on every administrator's Notifications page."""
    users = ((_read(state / "users.json") or {}).get("users") or {})
    for u in users.values() if isinstance(users, dict) else []:
        uid = str((u or {}).get("uid") or "")
        if (u or {}).get("role") not in ("owner", "admin") or not re.fullmatch(r"u_[0-9a-f]{8}", uid):
            continue
        f = state / "notices" / f"{uid}.json"
        rows = _read(f)
        rows = rows if isinstance(rows, list) else []
        row = {"id": f"n{time.time_ns():x}0", "at": int(time.time()), "kind": "said", "level": "info", "text": text[:600]}
        f.parent.mkdir(parents=True, exist_ok=True)
        _write(f, [row] + rows[:299])


def _amd(state):
    """The containers set to an AMD card, their setting taken off."""
    path = state / "devapps.json"
    doc = _read(path)
    if not isinstance(doc, dict):
        return []
    went = []
    for project, insts in doc.items():
        if not isinstance(insts, dict):
            continue
        for inst, rec in insts.items():
            if isinstance(rec, dict) and rec.get("gpu") == "amd":
                rec.pop("gpu")
                went.append(f"{project}" if inst == "main" else f"{project} ({inst})")
    if went:
        _write(path, doc)
    return went


MAC_SAID = "A Mac is no longer a node"


def _said(state, words):
    """Whether a notice on anybody's page already says `words`."""
    return any(words in str(r.get("text") or "")
               for f in (state / "notices").glob("*.json")
               for r in (_read(f) or []) if isinstance(r, dict))


def _macs(state):
    """The names of the nodes whose agent last said macOS, retired ones
    left out; [] when the controller's database cannot be read."""
    db = state / "aerieos.db"
    if not db.is_file():
        return []
    try:
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            rows = con.execute("SELECT name, state, reported FROM nodes").fetchall()
        finally:
            con.close()
    except sqlite3.Error:
        return []
    out = []
    for name, st, rep in rows:
        try:
            fam = ((json.loads(rep or "{}").get("distro") or {}).get("family"))
        except (ValueError, AttributeError):
            continue
        if fam == "macos" and st != "retired":
            out.append(str(name or "a node"))
    return out


def run(ctx):
    state = Path(ctx["state"])
    went = _amd(state)
    if went:
        _tell(state, "A container is no longer given an AMD card: the GPU setting of "
              + ", ".join(went) + " is taken off, and each runs without the card from its next build.")
    macs = _macs(state)
    if macs and not _said(state, MAC_SAID):
        _tell(state, MAC_SAID + ": remove " + ", ".join(macs) + " on the Nodes page, "
              "and take the agent off each Mac with the provisioner it was enrolled by (--remove).")
