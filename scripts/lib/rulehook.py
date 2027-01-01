"""What a session's hooks keep between calls about the house rules.

Two small records, on the machine the session runs on, in the account's
own folder for the space (scopedir.scope_dir) beside bb-check-relay's stamp:

  fired/<conversation id>  the named rules this conversation was told,
                           one name a line, so the SessionStart hook can
                           say them again after a summary drops them
                           (Claude Code keeps the id across a compaction);
  guards.json              what the Bash guard refuses in this project, as
                           the controller last said, kept a minute so a
                           node does not ask on every command.

Here rather than in the hooks themselves because three of them read and
write it (bb-work-note, bb-prompt-relay, bb-rule-hook), and in scripts/lib
because a node carries this directory and not the dashboard's modules.
Every function of the records swallows its own failures: a hook that cannot
keep a note is never worth a turn.

And what those three share besides, each being a program of its own started
for one call: on_node (which half of AerieOS this is), post_hook (a word to
the controller's hook endpoint) and write_json (the writer the dashboard's
modules are handed when a hook runs them on the controller).
"""
import base64
import json
import os
import re
import time

import agentids
import product

from scopedir import scope_dir

# cmdmatch, the shell reader, is loaded by the two functions that read a
# command (refused, search_patterns): four hooks load this module, and one
# of them reads a command.

GUARDS_FOR = 60                 # seconds a node's copy of the guards is used
FIRED_FOR = 14 * 86400          # a conversation's record kept this long after its last write
_ID = re.compile(r"^[A-Za-z0-9._-]{1,128}$")


def on_node():
    """True on a node, as common.sh's on_node answers the shell. There the
    notebook, the rules and the feed are the controller's and a hook asks
    for them with post_hook; on the controller it reads the store itself."""
    return product.env("ROLE").lower() in ("node", "worker", "agent")


def _token_fields(tok):
    """(the space a session token names, when it stops being good as a unix
    time), or ("", 0) for what is not one: the two fields the `aerie`
    command reads off it (bb_token_fields)."""
    if not tok.startswith("bbs_"):
        return "", 0
    raw = tok[len("bbs_"):]
    try:
        body = base64.urlsafe_b64decode(raw + "=" * (-len(raw) % 4)).decode("utf-8", "replace")
    except (ValueError, TypeError):
        return "", 0
    bits = body.split("|")
    project = re.sub(r"[^A-Za-z0-9._-]", "", bits[0])
    ends = re.sub(r"[^0-9]", "", bits[1] if len(bits) > 1 else bits[0])
    return project, int(ends) if ends else 0


def session_token():
    """The session's token as it stands now: the later-ending of the one in
    the environment and the kept copy, which every answer of the controller
    renews and the agent refreshes for an idle session (bbapi.keep_token).
    The environment's is the token the session started with and cannot be
    changed under a running program: it runs out twelve hours on, and a
    hook that sent it was refused as not signed in from then, so a session
    a day old was never told the controller had updated, got no rule's text
    on an edit, and its prompts and turn ends never reached the controller.
    As the `aerie` command chooses (bb_token_now) and the gate reads."""
    tok = os.environ.get("AERIE_TOKEN", "")
    named, ends = _token_fields(tok)
    project = named or os.environ.get("AERIE_PROJECT", "")
    if not project or "/" in project:
        return tok
    try:
        with open(scope_dir(project, "token")) as f:
            kept = f.readline().strip()
    except (OSError, ValueError):
        return tok
    kept_ends = _token_fields(kept)[1]
    now = time.time()
    if kept and kept_ends > now and (not tok or ends <= now or kept_ends > ends):
        return kept
    return tok


def post_hook(body, timeout=10):
    """One word to the controller's hook endpoint, with the session's own
    token as it stands now (session_token): how a session on a node reaches
    the store it cannot read or write
    (roadmap #24). The answer, or {} for anything that is not one. Every
    word names which coding agent's session speaks and its slot
    on the space, which the launcher sets, because the controller
    counts each one as heard from that session (hooks.verb)."""
    # A hook runs under a timeout of its own: a call here never waits out a
    # restarting controller (bbapi.request), it says so at once.
    os.environ["AERIE_CONTROLLER_WAIT"] = "0"
    import bbapi
    body = {**body, "agent": os.environ.get("AERIE_AGENT") or "", "slot": os.environ.get("AERIE_SLOT") or "1",
            "began": os.environ.get("AERIE_BEGAN") or ""}
    r = bbapi.call("/api/v1/hook", body, auth="Bearer " + session_token(), timeout=timeout)
    return r if isinstance(r, dict) else {}


def write_json(p, d):
    """A store's file written beside itself and moved into place: what a
    hook hands the dashboard's modules (rules, roadmap, bugs, overlap, chat,
    users) as their writer when it runs them on the controller. The
    dashboard's own writer where a hook runs beside it, which it does on
    the controller: a temporary of its own name, and never over a file
    that could not be read."""
    try:
        import statefile
    except ImportError:
        statefile = None
    if statefile is not None:
        return statefile.write_json(p, d)
    tmp = f"{p}.new"
    with open(tmp, "w") as f:
        json.dump(d, f, indent=2)
    os.replace(tmp, p)


def _fired_file(project, conversation):
    if not _ID.match(str(conversation or "")) or not project:
        return ""
    return scope_dir(project, "fired", conversation)


def remember(project, conversation, names):
    """Add these rule names to what this conversation was told."""
    f = _fired_file(project, conversation)
    names = [n for n in (names or []) if re.match(r"^[a-z0-9][a-z0-9-]{0,39}$", str(n))]
    if not f or not names:
        return
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        have = set(fired(project, conversation))
        with open(f, "a") as out:
            for n in names:
                if n not in have:
                    out.write(n + "\n")
                    have.add(n)
        _prune(os.path.dirname(f))
    except OSError:
        pass


def fired(project, conversation):
    """The rule names this conversation was told, in the order it heard them."""
    f = _fired_file(project, conversation)
    try:
        with open(f) as src:
            return [ln.strip() for ln in src if ln.strip()]
    except OSError:
        return []


def _prune(d):
    now = time.time()
    try:
        for e in os.scandir(d):
            if e.is_file() and now - e.stat().st_mtime > FIRED_FOR:
                os.unlink(e.path)
    except OSError:
        pass


def cached_guards(project, stale=False):
    """The guards as last fetched, or None when there is no fresh copy;
    `stale` takes any copy, for when the controller does not answer."""
    f = scope_dir(project, "guards.json")
    try:
        if not stale and time.time() - os.stat(f).st_mtime > GUARDS_FOR:
            return None
        with open(f) as src:
            got = json.load(src)
        return got if isinstance(got, list) else None
    except (OSError, ValueError):
        return None


def keep_guards(project, guards):
    f = scope_dir(project, "guards.json")
    try:
        os.makedirs(os.path.dirname(f), exist_ok=True)
        with open(f + ".new", "w") as out:
            json.dump(guards, out)
        os.replace(f + ".new", f)
    except OSError:
        pass


def refused(guards, command, background=False):
    """(the guard that refuses this shell line, the command as read) or
    None. `guards` is rules.guards()'s list, from the store or the
    controller; one marked `foreground` refuses only a call that is not run
    in the background."""
    import cmdmatch
    for g in guards or []:
        if background and g.get("foreground"):
            continue
        hit = cmdmatch.first_match(command, g.get("refuse") or [])
        if hit:
            return g, hit[0]
    return None


def refusal(g, command):
    """What a refused Bash call is told, in place of running. `command` is
    the line as the session wrote it: the part refused hands back is
    cmdmatch's words joined again, which read `2>&1` as `2 >` and dropped
    quotes, so a session could not see what to change."""
    # A rule kept from a release before says the product's first word as its author.
    whose = {agentids.SHIPPED_WORD: "AerieOS's briefing", product.ORIGIN: "AerieOS's briefing",
             agentids.SESSION_WORD: "a note a session left"}.get(g.get("by"), "the operator's house rule")
    line = " ".join(str(command).split())
    return (f"Refused by {whose} [{g.get('name', '')}], and nothing in this call ran: `{line[:200]}"
            f"{'…' if len(line) > 200 else ''}` is a line it does not let run.\n{g.get('text', '')}\n"
            "Do it the way the rule says. If the rule is wrong for what you are doing, say so in "
            "your reply and leave it to the person; do not run it another way.")


# ---- the map first -----------------------------------
# A grep for where something is defined, or where it is called, is a
# question the code map answers in one call with the function's own
# comment (`aerie map find`). A session that greps for it anyway is handed
# the map's answer beside its search, so the lookups the map would have
# saved are not spent. The search still runs: this adds, never refuses.

_DEF_WORDS = r"(?:async\s+function|function|def|class|fn|func|fun|interface|struct|enum|const|let|var|type)"
# At the pattern's start, after its modifiers: "does not let run" and "the
# type field" are text, never a lookup of run or field.
_DEF = re.compile(r"^\^?\s*(?:(?:export|pub|public|private|static|async|default)\s+)*" + _DEF_WORDS
                  + r"\s+([A-Za-z_][A-Za-z0-9_]{2,})")
_CALL = re.compile(r"^([A-Za-z_][A-Za-z0-9_]{3,})\($")
MAP_NAMES = 2
MAP_LINES = 6


def find_answers(names, out):
    """[(name, its answer's lines)] out of one `aerie map find NAME...`: one
    name's answer is the whole output, several each sit under the line that
    asks for it (codemap.py's find)."""
    lines = (out or "").strip().splitlines()
    if len(names) == 1:
        return [(names[0], lines)]
    got, cur = {}, None
    for ln in lines:
        if ln.startswith("$ aerie map find "):
            cur = ln[len("$ aerie map find "):]
            got[cur] = []
        elif cur is not None:
            got[cur].append(ln)
    return [(n, got.get(n, [])) for n in names]


def _plain(pattern):
    """A regex as the words it looks for: anchors, word edges and the
    escapes a person types around a name taken out."""
    p = str(pattern or "")
    for a, b in (("\\b", ""), ("\\<", ""), ("\\>", ""), ("\\s+", " "), ("\\s*", " "),
                 ("\\(", "("), ("[[:space:]]+", " "), ("[[:space:]]*", " ")):
        p = p.replace(a, b)
    return p.strip().lstrip("^").rstrip("$")


def symbols(pattern):
    """The names a search pattern is looking up: `def NAME`, `function
    NAME`, `class NAME` and the like, or `NAME(` alone. Nothing for a
    search of text."""
    out = []
    for alt in re.split(r"\\?\|", str(pattern or "")):
        p = _plain(alt)
        m = _DEF.match(p) or _CALL.match(p.replace(" ", ""))
        if m and m.group(1) not in out:
            out.append(m.group(1))
    return out[:MAP_NAMES]


def search_patterns(command):
    """The patterns of the code searches a shell line runs: grep -r, rg and
    git grep, each's first pattern (or its -e ones)."""
    import cmdmatch
    out = []
    for w in cmdmatch.commands(command):
        if w[:2] == ["git", "grep"]:
            args = w[2:]
        elif w[:1] in (["grep"], ["egrep"], ["rg"]):
            args = w[1:]
        else:
            continue
        pats = [args[i + 1] for i, a in enumerate(args[:-1]) if a in ("-e", "--regexp")]
        if not pats:
            pats = [a for a in args if not a.startswith("-")][:1]
        out += pats
    return out


# ---- the rule checks run in the background ----------------------------
# bb-check-relay starts `aerie rules check` detached for a project whose new
# asks cut a test run, so the person's next message is not held behind the
# suite. Its run is one record beside the stamp: the tree it measured, its
# process, and once it ends its exit and output; bb-prompt-relay says a
# failure on the next prompt, once.
def _run_file(project):
    return scope_dir(project, "checked.run")


def check_run(project):
    """The last background run of the rule checks: {stamp, pid, rc, out,
    told}; {} when there is none or it cannot be read."""
    try:
        with open(_run_file(project)) as f:
            rec = json.load(f)
        return rec if isinstance(rec, dict) else {}
    except (OSError, ValueError):
        return {}


def _write_run(project, rec):
    try:
        os.makedirs(scope_dir(project), exist_ok=True)
        tmp = _run_file(project) + ".tmp"
        with open(tmp, "w") as f:
            json.dump(rec, f)
        os.replace(tmp, _run_file(project))
    except OSError:
        pass


def check_start(project, stamp, argv, cwd, env):
    """Start the checks detached, as the leader of their own process group
    (so a newer hand-back can end the whole run), recording their verdict
    into the run's record when they end."""
    import subprocess
    import sys
    try:
        p = subprocess.Popen([sys.executable, os.path.abspath(__file__), "--check-run", project, stamp, cwd,
                              json.dumps(argv)],
                             cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                             stderr=subprocess.DEVNULL, start_new_session=True)
    except OSError:
        return
    _write_run(project, {"stamp": stamp, "pid": p.pid, "rc": None, "out": "", "at": int(time.time())})


def check_failed(project):
    """A failed background run not yet said, as one line for the next
    prompt; marked said. "" when there is nothing to say."""
    rec = check_run(project)
    if rec.get("rc") in (None, 0, 75) or rec.get("told"):
        return ""
    out = rec.get("out") or ""
    if "another dashboard test run is going" in out:
        return ""
    rec["told"] = True
    _write_run(project, rec)
    fails = [ln.strip() for ln in (rec.get("fails") or out.splitlines()) if ln.lstrip().startswith("FAIL")][:8]
    return ("The house rules' checks that ran in the background when you last handed back "
            "failed on that tree (bb-check-relay; this space's new asks cut a test run, so "
            "the hand-back was not held for them). Fix what failed, or say plainly why it cannot "
            "pass:\n" + ("\n".join(fails) if fails else out.strip()[-800:]))


def _check_main(project, stamp, cwd, argv):
    import subprocess
    try:
        r = subprocess.run(json.loads(argv), cwd=cwd, capture_output=True, text=True, timeout=3600)
        rc, out = r.returncode, (r.stdout or "") + (r.stderr or "")
    except (OSError, ValueError, subprocess.SubprocessError) as e:
        rc, out = 75, str(e)
    rec = check_run(project)
    # A newer run took the record while this one ran: its verdict is not this.
    if rec.get("stamp") != stamp or rec.get("pid") != os.getpid():
        return
    # The failing lines whole, wherever they fell: the tail alone lost the
    # design suite's own FAIL line behind its passing ones.
    fails = [ln for ln in out.splitlines() if ln.lstrip().startswith("FAIL")][:40]
    rec.update(rc=rc, out=out[-20000:], fails=fails, ended=int(time.time()))
    _write_run(project, rec)


if __name__ == "__main__":
    import sys
    if sys.argv[1:2] == ["--check-run"] and len(sys.argv) == 6:
        import contextlib
        # A hook's helper never raises: a run that cannot record its end is
        # read as one that never ended, and the next hand-back runs it again.
        with contextlib.suppress(Exception):
            _check_main(*sys.argv[2:6])

