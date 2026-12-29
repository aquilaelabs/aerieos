"""The coding agents this place runs, as rows, for the programs that cannot
import the dashboard.

    rows()             every agent's row, in the one order
    row(agent)         one of them, {} for no such agent
    ids()              their ids
    first()            the one a record or an argument that names none is
    commands()         the programs they run as, by the name a process list shows
    background(h, a)   whether a shell call runs in the background, as a row says how
    settings_row(a)    the row of the agent whose settings call its guards itself
    SESSION_WORD       what a record stores for a session's change

An agent is a pack, and its row is its manifest's `agent` as the controller
checked it (scripts/dashboard/agents.py row_of): the ones a release carries
and the ones a person added, alike. The controller writes the rows into the
bundle every node takes (config/agents.json), and that file is what is read
here: bb-agent-hook (how an agent is held to its hooks and launched),
login-list.py and login-flow.py (how one signs in and who is signed in) and
tidy.py read no other. Where there is no such file (the controller's own
tree, a test) the rows are asked of agents.py beside this folder.

Here, standard library only, because a node carries this folder and its root
reads a sign-in with nothing else on its path (python3 -I login-list.py).

    AGENT              an agent's id as a pattern, and what one names:
    CONV               a conversation's id as a pattern
    tree_of(folder)    (uid, agent, slot) of a session's worktree folder
    branch_names(b)    (agent, account name, slot) readings of its branch
"""
import json
import os
import re
import subprocess

# An agent's id: its pack's name, letters and digits with no dash
# (toolpacks.PACK_AGENT), which is what lets every name made from it be taken
# apart again. The one pattern: a reader that wrote its own left out the
# digits, or the agent, or the slot, and took another person's tree for
# nobody's. The shell's reading of it is session_dir's, in common.sh, and
# the node agent's its own copy, held to this one by unit/test_every_agent.py.
AGENT = r"[a-z][a-z0-9]{1,15}"
UID = r"u_[0-9a-f]{8}"
# A session's worktree folder: the account's uid, its agent where it is not
# the first, its slot past the first (u_xxxxxxxx-codex-2).
TREE = rf"({UID})(?:-({AGENT}))?(?:-([2-9]))?"
# A conversation's id, as every agent names one: Claude Code's and Codex's
# a UUID, OpenCode's ses_ and letters. The one pattern every reader holds an
# id to (the hooks, the controller, bb-tty's case, aerie transcripts): a
# letter or digit first, so it is never read as an option, then letters,
# digits, _ and -, so it is one word on a command line and one name in a
# folder, never a path.
CONV = r"[A-Za-z0-9][A-Za-z0-9_-]{0,99}"
_TREE, _BRANCH = re.compile(TREE), re.compile(rf"({AGENT})/(.+)")


def tree_of(folder):
    """(uid, agent, slot) of a session's worktree folder by its name, the
    agent "" for the first one's, or None for a folder that is no session's."""
    m = _TREE.fullmatch(str(folder or ""))
    return (m.group(1), m.group(2) or "", int(m.group(3) or 1)) if m else None


def branch_names(branch):
    """The ways a session's branch can be read, [(agent, account name,
    slot)], the whole name first: codex/sam-2 is an account called sam-2's
    first, and sam's second session's where there is no such account. [] for
    a branch no agent's name starts."""
    m = _BRANCH.fullmatch(str(branch or ""))
    if not m:
        return []
    out = [(m.group(1), m.group(2), 1)]
    if (tail := re.fullmatch(r"(.+)-([2-9])", m.group(2))):
        out.append((m.group(1), tail.group(1), int(tail.group(2))))
    return out


_HERE = os.path.dirname(os.path.realpath(__file__))
# The rows as a bundle carries them, beside its catalog of toolchains.
ROWS = os.path.join("config", "agents.json")


def _json(path):
    try:
        with open(path, encoding="utf-8") as f:
            got = json.load(f)
    except (OSError, ValueError):
        return None
    return got if isinstance(got, dict) else None


# The two words a released install's records hold that are no agent's own
# facts (scripts/dashboard/agent-words.json, which a bundle carries).
_WORDS = _json(os.path.join(_HERE, "..", "dashboard", "agent-words.json")) or {}
# What a record stores for a change a session made, whichever agent ran it.
SESSION_WORD = str(_WORDS.get("session_word") or "")
# ...and what one AerieOS ships carries as its author, beside the operator's
# and a session's.
SHIPPED_WORD = "shipped"
# The agent a record, an argument or a job that names none is read as.
UNNAMED = str(_WORDS.get("unnamed") or "")


def rows_file():
    """Where this place's rows are: the file AERIE_AGENTS_JSON names (a
    test's), else the bundle's, two folders above this one by this file's
    own path with its links followed, since a hook may be reached through a
    link and the bundle is where the link leads."""
    return os.environ.get("AERIE_AGENTS_JSON") or os.path.join(_HERE, "..", "..", ROWS)


def file_rows():
    """The rows that file holds, None where there is no such file: a place
    that is handed none asks agents.py (rows, below)."""
    doc = _json(rows_file())
    got = doc.get("agents") if doc is not None else None
    if not isinstance(got, list):
        return None
    return [r for r in got if isinstance(r, dict) and isinstance(r.get("id"), str) and r["id"]]


_kept = {"stamp": None, "rows": []}


def rows():
    """Every agent's row, in the one order: the file's, read again when it
    changes, or agents.py's where this place has no file."""
    path = rows_file()
    try:
        st = os.stat(path)
        stamp = (path, st.st_mtime_ns, st.st_size)
    except OSError:
        stamp = (path, None, None)
    if stamp != _kept["stamp"]:
        got = file_rows()
        if got is None:
            got = _asked()
        _kept.update(stamp=stamp, rows=got)
    return list(_kept["rows"])


def _asked():
    """The rows as agents.py beside this folder makes them, [] where it is
    not there or cannot (a node, which has the file)."""
    import sys
    there = os.path.join(_HERE, "..", "dashboard")
    if there not in sys.path:
        sys.path.insert(0, there)
    try:
        import agents  # noqa: PLC0415
        return [dict(a.row) for a in agents.computed()]
    except Exception:  # noqa: BLE001 (a reader with no dashboard beside it has no rows to ask for)
        return []


def row(agent):
    """An agent's row, {} for no such agent."""
    return next((r for r in rows() if r["id"] == str(agent or "")), {})


def stand(agent, home=None):
    """The files this agent's program wants standing before it reads its
    sign-in (its row's signin.present), each made empty where it is not
    there: the account's own and nobody else's to read, reached through no
    link, the folder it is in made with it. A program that reads the
    sign-in it keeps only beside such a file says it is not signed in
    without it, with the sign-in there. The ones made, by name; a file that
    cannot be made is passed over, and the program says what it says."""
    home = home or os.environ.get("HOME") or ""
    made = []
    present = (row(agent).get("signin") or {}).get("present")
    for rel in (present if isinstance(present, list) else [])[:4]:
        if not (home and isinstance(rel, str) and re.fullmatch(r"[A-Za-z0-9._/-]{1,200}", rel) and not rel.startswith("/")
                and not any(p in ("", ".", "..") for p in rel.split("/"))):
            continue
        path = os.path.join(home, rel)
        try:
            os.makedirs(os.path.dirname(path), mode=0o700, exist_ok=True)
            os.close(os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | os.O_NOFOLLOW, 0o600))
            made.append(rel)
        except OSError:
            pass                            # there already, or not this account's to make
    return made


def program_says(agent, timeout=20):
    """The agent's own program's word on whether it is signed in (its row's
    launch.signed_in.status), True or False; None where it has no such verb
    or could not be asked. What it wants standing is made first (stand)."""
    said = (row(agent).get("launch") or {}).get("signed_in") or {}
    if not (isinstance(said, dict) and said.get("status")):
        return None
    stand(agent)
    try:
        r = subprocess.run([str(w) for w in said["status"]], capture_output=True, text=True, timeout=timeout, check=False, stdin=subprocess.DEVNULL)
    except (OSError, subprocess.SubprocessError):
        return None
    out = (r.stdout or "") + (r.stderr or "")
    if said.get("out_squeezed"):
        return str(said["out_squeezed"]) not in "".join(out.split())
    if said.get("out_starts"):
        return not out.strip().lower().startswith(str(said["out_starts"]).lower())
    return r.returncode == 0


def ids():
    """The agents' ids, in the one order."""
    return tuple(r["id"] for r in rows())


def first():
    """The agent a record, a tree or an argument that names none is read
    as: the one the stored word names, whether or not it is installed here
    (agents.default_id on the controller). Never another agent standing in
    for it: a session's tree and branch are named by this, and they would
    move the day the stored word's agent was installed."""
    got = ids()
    return UNNAMED or (got[0] if got else "")


def pick():
    """The agent a command that names none is about, for a person: the
    stored word's where it is installed here, the first of the others
    where it is not, "" with none (agents.default on the controller)."""
    got = ids()
    return UNNAMED if UNNAMED in got else (got[0] if got else "")


def background(hooks, spec):
    """(whether this shell call runs in the background, how this agent says
    so): True or False where its row says how (hooks.background), and None
    where it does not, read from the call's own arguments (`spec`). The one
    reading for every agent: bb-agent-hook's for an agent whose hooks call
    it, bb-rule-hook's for one whose settings call the guard itself. An
    agent is never refused for want of a thing AerieOS does not know it has."""
    how = hooks.get("background") if isinstance(hooks, dict) else None
    if how == "always":
        return True, ""
    if not isinstance(how, dict):
        return None, ""
    arg = str(how.get("arg") or "")
    v = spec.get(arg) if isinstance(spec, dict) else None
    # Some programs hand every argument over as text ("500", "true"), and it
    # means what the number or the word does.
    if isinstance(v, str) and "is" not in how:
        said = v.strip().lower()
        v = True if said == "true" else float(said) if re.fullmatch(r"[0-9]{1,12}(\.[0-9]{1,6})?", said) else v
    if "most" in how:
        num = isinstance(v, (int, float)) and not isinstance(v, bool)
        return num and v <= how["most"], f"{arg} at {how['most']} or less"
    if "is" in how:
        return v == how["is"], f"{arg} set to {how['is']}"
    return v is True, f"{arg} set to true"


def settings_row(agent=""):
    """The row of the agent whose hooks are written into its own settings
    (hooks.shape settings), whose guards it calls itself and not through
    bb-agent-hook: `agent` where that is one, else the first such row, {}
    with none."""
    mine = row(agent) if agent else {}
    if (mine.get("hooks") or {}).get("shape") == "settings":
        return mine
    return next((r for r in rows() if (r.get("hooks") or {}).get("shape") == "settings"), {})


def commands():
    """The programs a session's agent runs as, by the name a process list
    shows."""
    return tuple(dict.fromkeys(str(r.get("command") or r["id"]) for r in rows()))


if __name__ == "__main__":
    import sys
    if sys.argv[1:] == ["--first"]:
        # The agent a session that names none is, for the shell library.
        print(first())
    elif sys.argv[1:] == ["--pick"]:
        # The agent a command that names none is about, for a person.
        print(pick())
    elif sys.argv[1:] == ["--programs"]:
        # Every agent this install has, a line each for the shell: its id,
        # the program a session of it runs, and its name as a person reads
        # it (tabs between; nothing printed where there is none).
        for r in rows():
            print("\t".join((r["id"], str(r.get("command") or r["id"]), str(r.get("name") or r["id"]))))
