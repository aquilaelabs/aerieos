"""Behind `aerie bug` (cmd_bug in bb): the bug tracker's CLI half, the side a
session drives, read and written through dashboard/bugs.py, the module
the dashboard writes it with.

Arguments: bugs.py's path, the project, then the words of the verb
(list, show N, add TEXT, note, fix, close, reopen, rm, begin, commit,
revert, pending, history, ...). DASHBOARD_STATE says where the notebook's
files are, AERIE_WORKSPACE where the projects are, and AERIE_ACCOUNT_UID which
seat this session sits in.
"""
import os
import re
import sys
import time

import dash
import histflags
from say import SAY, EXIT_HELD, held as end_held, need

_here = dash.beside(sys.argv[1])
bugs = dash.load("bugs", _here)
# What a record stores for a change a session made (agents.py SESSION_WORD).
SESSION = bugs.agents.SESSION_WORD
write_json = dash.statefile(_here).write_json
_state = os.environ.get("DASHBOARD_STATE", "/config")
# The account behind a change, as the roadmap's verbs name it: a batch is
# one seat's, and the two verbs are the same seat.
bugs.configure(write_json=write_json, state=_state, actor=lambda: dash.account_name(_state))

# The roadmap's half of a notebook batch, and the coordinator over the two.
# `aerie bug begin` and `aerie roadmap begin` are the same command reached from
# either tab's name: one batch covers the notebook, so it would be a lie for
# the tracker to have a private one.
_roadmap = dash.load("roadmap", _here)
_roadmap.configure(write_json=write_json, state=_state, actor=lambda: dash.account_name(_state))
_nb = dash.load("notebook", _here)
_nb.configure(roadmap_mod=_roadmap, bugs_mod=bugs)

proj, argv = sys.argv[2], sys.argv[3:]
# `--format json|yaml|markdown` or `--json` on a list or a show.
fmt, argv = dash.format_flag(argv)
op = argv[0] if argv else "list"
rest = argv[1:]
records = dash.load("records", _here)


def dump_records(rs):
    sys.stdout.write(records.dump(records.document("bugs", rs, proj), fmt))

import ids  # noqa: E402 (bugs.py put its directory on sys.path)
import product  # noqa: E402
import pending  # noqa: E402 (the approval queue, roadmap #27)

# A title that names the product: any name it has or had, a camel-cased one
# also as two words, or bb, the first command.
NAMES_PRODUCT = re.compile(r"\b(?:" + "|".join(
    r" ?".join(re.escape(part) for part in re.split(r"(?<=[a-z])(?=[A-Z])", w))
    for w in dict.fromkeys((product.NAME, product.SHORT, product.COMMAND, product.SLUG, *product.EARLIER_NAMES,
                            *product.EARLIER_SLUGS, *product.EARLIER_COMMANDS, "bb")) if w) + r")\b", re.I)


def B(n):
    return ids.label("bugs", n) if n is not None else ""


def behind(n, verb, args, summary):
    """A verb aimed at a report that is still waiting for approval: a note
    or a field edit rides behind it, anything else is refused. See the
    roadmap's twin. True when dealt with here."""
    rec = pending.held(proj, "bugs", n)
    if rec is None:
        return False
    if verb is None:
        print(f"{SAY} ERROR: {B(n)} is still waiting for the operator's "
              "approval; there is nothing to close or drop yet. `aerie bug pending`",
              file=sys.stderr)
        sys.exit(1)
    r = pending.hold(proj, "bugs", verb, args, summary, number=n, after=rec["id"])
    need(r)
    end_held(f"held behind {B(n)}: it lands with that report when the operator "
             "approves it, and goes if they deny it")


def closing(words):
    """The bugs a close names and the note's words: the first word is a bug
    (with its letter or without), and each word after it that carries the
    letter is one more; a bare number after the first is the note's."""
    words = list(words)
    ns = [ident(words.pop(0))]
    while words and re.fullmatch(r"[Bb]\d+", words[0]):
        ns.append(ident(words.pop(0)))
    return ns, words


def ident(word):
    """The bug a verb names, with the letter checked first: `aerie bug fix R12`
    stops here saying R12 is a roadmap item. See cmd_roadmap's twin."""
    n, err = ids.parse("bugs", word)
    if err:
        print(f"{SAY} ERROR: {err}", file=sys.stderr)
        sys.exit(1)
    if n is None:
        print(f"{SAY} ERROR: not a bug number: {word!r}; they are "
              "B1, B2, ...", file=sys.stderr)
        sys.exit(1)
    return n


def line(b):
    mark = " " if b.get("status") == "open" else "x"
    extra = "" if b.get("status") == "open" else f"  [{b['status']}]"
    return (f"  [{mark}] {B(b['id']):>4}  ({b.get('severity', 'medium')})  "
            f"{b['title']}{extra}")


def show(b):
    print(line(b))
    for k in ("area", "repro", "expected", "actual", "notes"):
        if b.get(k):
            body = b[k].replace("\n", "\n" + " " * 12)
            print(f"  {k:>8}: {body}")
        if k == "repro":
            # Beside how, whether it does.
            print(f"  {'happens':>8}: {bugs.REPRODUCES_WORDS.get(b.get('reproduces') or 'untried', '?')}")
    when = time.strftime("%d %b %H:%M", time.localtime(b.get("at", 0)))
    # A session's record by the agent whose session it was, where it says.
    print(f"  {'by':>8}: {b.get('agent') or b.get('by', '?')} · {when}"
          + (f" · {b['status']}: {b.get('status_note', '')}"
             if b.get("status") != "open" else ""))
    # The versions (roadmap #6): blank where the report predates the stamp
    # or the tree had nothing honest to say, never a guess.
    if b.get("seen_in") or b.get("seen_on"):
        print(f"  {'seen in':>8}: {b.get('seen_in') or '?'}"
              + (f" · on image {b['seen_on']}" if b.get("seen_on") else ""))
    if b.get("fixed_in"):
        print(f"  {'closed in':>8}: {b['fixed_in']}")


def rows():
    return bugs.payload(proj)["bugs"]


def stop_if_aerieos(said, here):
    """Exit before filing when `said` (a title and its area) names AerieOS in
    another project's tracker, whose bug is usually AerieOS's (aerie report
    is for it): asked before it is filed rather than said after. --here is
    the answer "it is this project's own". Not where the project has
    reporting AerieOS bugs off, nor on AerieOS's own tree, whose tracker it
    is. What to do comes first in the line, and both ways on are commands
    to copy."""
    import prefs
    if not here and prefs.get(proj).get("report") != "deny" \
            and not own_tree(os.path.join(os.environ.get("AERIE_WORKSPACE", "/workspace"), proj)) \
            and re.search(NAMES_PRODUCT, said):
        print(f"{SAY} not filed yet. Send it with aerie report \"what happened\" [--area A] "
              f"[--repro \"...\"] if it is a problem with AerieOS itself, or add --here if it is "
              f"{proj}'s own bug. It names AerieOS or aerie, and AerieOS's problems go to its "
              f"maintainers, not into {proj}'s tracker, while {proj}'s setting Agents may: Report "
              "AerieOS bugs is on (off makes aerie bug add file here)",
              file=sys.stderr)
        sys.exit(1)


def own_tree(root):
    """Whether a project's tree is AerieOS's own source: there, a
    bug that names AerieOS or aerie is this tracker's, since its readers are
    AerieOS's maintainers, and sending it to aerie report sent it to them by
    the long way round."""
    return all(os.path.isfile(os.path.join(root, f)) for f in
               ("config/templates/briefing.md", "scripts/dashboard/server.py", "scripts/aerie"))


def pull_flags(args):
    """--sev/--area/--repro/--reproduces/--expected/--actual/--notes/--report out of an argv,
    leaving the words that make the title."""
    words, out, i = [], {}, 0
    names = {"--sev": "severity", "--severity": "severity", "--area": "area",
             "--repro": "repro", "--reproduces": "reproduces", "--expected": "expected",
             "--actual": "actual", "--notes": "notes", "--report": "report"}
    while i < len(args):
        # Anything else that looks like a flag is asked about or refused, not
        # glued onto the title: `aerie bug add "T" --help` filed "T --help"
        # (diagnostics #112). After `--` every word is the title's.
        if args[i] == "--":
            words.extend(args[i + 1:])
            break
        if args[i] in ("--help", "-h"):
            print("usage: aerie bug add TITLE [--sev low|medium|high] [--area AREA] [--repro HOW "
                  "--reproduces always|sometimes|once|untried] [--expected ..] [--actual ..] [--notes ..] "
                  "[--report N] [--here]; -- ends the flags. --report N files diagnostics report N "
                  "(aerie diag reports): its words, area, repro and whether it reproduces, unless given here")
            sys.exit(0)
        if args[i].startswith("--") and args[i] not in names:
            print(f"{SAY} ERROR: aerie bug add does not take {args[i]} (it takes --sev, --area, --repro, "
                  "--reproduces, --expected, --actual, --notes, --report and --here; -- before a title word "
                  "that starts with --)",
                  file=sys.stderr)
            sys.exit(1)
        if args[i] in names:
            if i + 1 >= len(args):
                print(f"{SAY} ERROR: {args[i]} needs a value after it",
                      file=sys.stderr)
                sys.exit(1)
            out[names[args[i]]] = args[i + 1]; i += 2
        else:
            words.append(args[i]); i += 1
    return " ".join(words).strip(), out


if op in ("list", "ls"):
    # Same banner the roadmap's listing carries, for the same batch. A session
    # that opened one on the roadmap and then came here to file something
    # should not have to remember that its notes are unrecorded.
    _b = _nb.state(proj)
    if _b:
        print(f"  [batch open: {_b['changes']} change"
              f"{'' if _b['changes'] == 1 else 's'} unrecorded across this "
              "notebook; aerie bug commit, or revert]")
    open_rows = [b for b in rows() if b.get("status") == "open"]
    if fmt != "text":
        dump_records(open_rows); sys.exit(0)
    if not open_rows:
        print(f"no open bugs on {proj}; `aerie bug all` includes the closed ones")
    for b in open_rows:
        print(line(b))
elif op == "all":
    if fmt != "text":
        dump_records(rows()); sys.exit(0)
    if not rows():
        print(f"nothing in {proj}'s bug tracker")
    for b in rows():
        print(line(b))
elif op in ("begin", "commit", "revert"):
    # The same batch `aerie roadmap begin` opens: one over the whole notebook,
    # reached from whichever tab's name you happened to be thinking in.
    if op == "begin":
        need(_nb.begin(proj))
        print(f"batch open on {proj}'s notebook: the bug tracker and the "
              "roadmap both. Commit or revert it")
    elif op == "commit":
        r = _nb.commit(proj); need(r)
        print(f"committed: {r['written']} entr{'y' if r['written'] == 1 else 'ies'}"
              + (f", {r['folded']} folded into them" if r["folded"] else ""))
    else:
        r = _nb.revert(proj); need(r)
        print(f"reverted: the tracker and the roadmap are back as they were, "
              f"{r['dropped']} change{'' if r['dropped'] == 1 else 's'} dropped")
elif op in ("find", "search"):
    # Over the bugs themselves, not over the log. `history --find` searches
    # what happened; this searches what is *on file*: the area and the repro
    # above all, which is how you find out whether the thing you just tripped
    # over is already known.
    if not rest:
        print("usage: aerie bug find <text>", file=sys.stderr); sys.exit(1)
    needle = " ".join(rest).lower()
    hits = [b for b in rows()
            if any(needle in str(b.get(k, "")).lower()
                   for k in ("title", "area", "repro", "expected", "actual",
                             "notes", "status_note"))]
    if not hits:
        print(f"nothing in {proj}'s tracker mentions that")
    for b in hits:
        print(line(b))
elif op == "show":
    if not rest:
        print("usage: aerie bug show <n>", file=sys.stderr); sys.exit(1)
    n = ident(rest[0])
    b = next((x for x in rows() if x.get("id") == n), None)
    if b is None:
        print(f"{SAY} ERROR: no bug {B(n)} here", file=sys.stderr)
        sys.exit(1)
    if fmt != "text":
        dump_records([b]); sys.exit(0)
    show(b)
elif op == "add" and "--from" in rest:
    # Reports from a file: `aerie bug add --from FILE` files each
    # record as one, with its severity, area, repro and the rest; a
    # record's id and status are ignored, since a new report takes the
    # next number and opens.
    src = rest[rest.index("--from") + 1] if rest.index("--from") + 1 < len(rest) else ""
    if not src:
        print(f"{SAY} ERROR: --from needs the file after it, or - for stdin", file=sys.stderr); sys.exit(1)
    try:
        doc = records.read(src)
    except (OSError, ValueError) as e:
        print(f"{SAY} ERROR: {src}: {e}", file=sys.stderr); sys.exit(1)
    if doc.get("kind") not in (None, "bugs"):
        print(f"{SAY} ERROR: {src} holds {doc['kind']} records, not bug reports", file=sys.stderr); sys.exit(1)
    # Every record asked the question one report is asked, before any is
    # filed, so a file is filed whole or not at all; --here answers it for
    # all of them. Its notes come across with the rest: a round trip of
    # aerie bug show --format yaml lost them.
    for rec in doc.get("records") or []:
        stop_if_aerieos(" ".join([str(rec.get("title") or ""), str(rec.get("area") or "")]), "--here" in rest)
    any_held = False
    for rec in doc.get("records") or []:
        fields = {k: str(rec[k]) for k in ("area", "repro", "expected", "actual", "reproduces", "notes") if rec.get(k)}
        r = bugs.add(proj, str(rec.get("title") or ""), by=SESSION,
                     severity=str(rec.get("severity") or "medium"), **fields); need(r)
        if r.get("held"):
            print(f"held for approval as {B(r['held'].get('number'))}: it lands when the operator approves it on the notebook"); any_held = True; continue
        print(f"filed {B(r['bug']['id'])}: {r['bug']['title']}")
    if any_held:
        # Some of them wait for a person: the code says so, the lines which.
        sys.exit(EXIT_HELD)
elif op == "add":
    here = "--here" in rest
    title, flags = pull_flags([a for a in rest if a != "--here"])
    # A diagnostics report taken into this tracker: its words,
    # area, repro and whether it reproduces come across unless given here,
    # and the note says where it came from. bb read it through aerie diag, the
    # diagnostics' own gate, into AERIE_BUG_REPORTS.
    if flags.get("report"):
        import json
        want = str(flags.pop("report")).lstrip("#")
        try:
            got = json.loads(os.environ.get("AERIE_BUG_REPORTS") or "{}").get("reports") or []
        except ValueError:
            got = []
        rep = next((x for x in got if str(x.get("id")) == want), None)
        if rep is None:
            print(f"{SAY} ERROR: no diagnostics report #{want} (aerie diag reports lists them)", file=sys.stderr)
            sys.exit(1)
        text = " ".join(str(rep.get("text") or "").split())
        title = title or text
        for k in ("area", "repro", "reproduces"):
            if rep.get(k) and not flags.get(k):
                flags[k] = rep[k]
        flags["notes"] = "\n\n".join(x for x in (
            f"From diagnostics report #{want}: {rep.get('project') or 'no space'}"
            + (f", {rep['by']}'s session" if rep.get("by") else "")
            + (f" on {rep['node']}" if rep.get("node") else "")
            + (f", build {rep['build']}" if rep.get("build") else "")
            + ("" if title == text else f". It said: {text}"),
            flags.get("notes") or "") if x)
        here = True
    # The title and the area, not the repro: a project's own bug is often
    # reproduced with bb (aerie capture reel ...), and two of one space's
    # were sent to aerie report for it.
    said = " ".join([title, str(flags.get("area") or "")])
    # A bug that names AerieOS, filed in another project's tracker, is
    # usually AerieOS's, which is what aerie report is for. Asked before it is
    # filed rather than said after: said after, a session filed AerieOS's
    # bug in its own tracker anyway and the operator had to tell it.
    # --here is the answer "it is this project's own". Not where the project
    # has reporting AerieOS bugs off, nor on AerieOS's own tree, whose
    # tracker it is.
    #
    #
    # What to do comes first in the line, and both ways on are commands to
    # copy: a session that read the first 200 bytes of the old one met
    # neither, filed nothing and reported nothing, and its containers
    # being out of reach went unsaid.
    stop_if_aerieos(said, here)
    r = bugs.add(proj, title, by=SESSION,
                 severity=flags.pop("severity", "medium"), **flags)
    need(r)
    if r.get("held"):
        h = r["held"]
        end_held(f"held for approval as {B(h['number'])}: it lands in the tracker "
                 "when the operator approves it on the notebook. `aerie bug pending` "
                 "lists what is waiting; you are told on a later turn what they decided")
    print(f"filed {B(r['bug']['id'])}: {r['bug']['title']}")
elif op == "note":
    # The everyday update: what a session learned about a bug it did not fix.
    # Appended rather than replacing, because the last analysis is not made
    # wrong by the next one; it is how the next one starts.
    if len(rest) < 2:
        print("usage: aerie bug note <n> \"what you learned\"", file=sys.stderr)
        sys.exit(1)
    n = ident(rest[0])
    b = next((x for x in rows() if x.get("id") == n), None)
    stamp = time.strftime("%d %b", time.localtime())
    if b is None:
        # A note on a report that is itself waiting: held behind it, with
        # the note stamped now, because that is when it was learned.
        held_notes = (pending.held(proj, "bugs", n) or {}).get("args", {}).get("notes", "")
        body = (held_notes + f"\n\n[{stamp}] " + " ".join(rest[1:])).strip()
        if behind(n, "edit", {"bug_id": n, "act": "noted", "notes": body},
                  f"note on {B(n)}: {' '.join(rest[1:])}"):
            sys.exit(0)
        print(f"{SAY} ERROR: no bug {B(n)} here", file=sys.stderr)
        sys.exit(1)
    # Written over the revision it was read at: a note added on the page in
    # between was overwritten by the whole field written back. Refused, the
    # notes are read again and the line appended to them, since a note only
    # ever adds.
    for _ in range(3):
        body = (b.get("notes", "") + f"\n\n[{stamp}] " + " ".join(rest[1:])).strip()
        r = bugs.edit(proj, n, by=SESSION, act="noted", notes=body, rev=b.get("rev"))
        if not r.get("conflict"):
            break
        b = next((x for x in rows() if x.get("id") == n), b)
    need(r)
    print(f"noted on {B(n)}")
elif op == "edit":
    if len(rest) < 3 or rest[1] not in ("title", "sev", "severity", "area",
                                        "repro", "reproduces", "expected", "actual", "notes"):
        print("usage: aerie bug edit <n> title|sev|area|repro|reproduces|expected|actual|notes"
              " \"...\"", file=sys.stderr)
        sys.exit(1)
    k = "severity" if rest[1] in ("sev", "severity") else rest[1]
    n = ident(rest[0])
    if behind(n, "edit", {"bug_id": n, k: " ".join(rest[2:])},
              f"{k} on {B(n)}: {' '.join(rest[2:])}"):
        sys.exit(0)
    r = bugs.edit(proj, n, by=SESSION, **{k: " ".join(rest[2:])})
    need(r)
    print(f"updated {k} on {B(n)}")
elif op in ("rm", "remove"):
    # For a report that should not exist: mis-filed, a duplicate, the wrong
    # project. A bug that was real and is dealt with gets `fix` or `wontfix`,
    # which keeps it; this does not, and says why in the log.
    if not rest:
        print("usage: aerie bug remove <n> [\"why it should not have been filed\"]",
              file=sys.stderr)
        sys.exit(1)
    n = ident(rest[0]); behind(n, None, None, None)
    r = bugs.remove(proj, n, why=histflags.reason(rest[1:]), by=SESSION); need(r)
    print(f"removed {B(n)}; closing keeps a bug, this does not")
elif op in ("fix", "wontfix", "na", "reopen"):
    if not rest:
        print(f"usage: aerie bug {op} <n> [B<n>...] [\"note\"]"
              + (" [--commit SHA]..." if op == "fix" else ""), file=sys.stderr); sys.exit(1)
    status = {"fix": "fixed", "wontfix": "wontfix", "na": "na",
              "reopen": "open"}[op]
    # The commits that fixed it, when it is not the one the space is
    # on: --commit SHA, repeated or comma-separated for several.
    commits, words = [], []
    i = 0
    while i < len(rest):
        if rest[i] == "--commit" and op == "fix" and i + 1 < len(rest):
            commits += [c for c in rest[i + 1].split(",") if c.strip()]
            i += 2
        else:
            words.append(rest[i])
            i += 1
    # Several bugs one commit fixed, closed together: the first word is a
    # bug (with its letter or without), and each word after it that carries the letter is
    # one more; a bare number after the first is the note's, so a note that starts
    # with a number is the note's. Every one is checked before any
    # is closed, so a slip half-applies nothing.
    if not words:
        print(f"usage: aerie bug {op} <n> [B<n>...] [\"note\"]", file=sys.stderr); sys.exit(1)
    ns, words = closing(words)
    have = {b.get("id") for b in bugs.payload(proj)["bugs"]}
    for n in ns:
        if n not in have and pending.held(proj, "bugs", n) is None:
            print(f"{SAY} ERROR: no bug {B(n)} here; nothing was closed", file=sys.stderr); sys.exit(1)
    for n in ns:
        behind(n, None, None, None)
        r = bugs.set_status(proj, n, status, note=" ".join(words), by=SESSION, commits=commits or None)
        need(r)
        # A sentence, not "B7 na": what the bug is now, in words.
        said = {"fixed": "marked fixed", "wontfix": "closed as won't fix",
                "na": "closed as not applicable", "open": "reopened"}[status]
        fixes = (r.get("bug") or {}).get("commits") or []
        print(f"{B(n)} {said}" + (f", fixed in {', '.join(fixes)}" if fixes else
                                   ("; no commit recorded: the space's tree holds changes not committed yet, "
                                    f"so name the fix's commit with aerie bug fixed-in {B(n)} SHA"
                                    if status == "fixed" else "")))
elif op == "fixed-in":
    # A bug's fix commits: listed, added, or taken off with --drop.
    if not rest:
        print("usage: aerie bug fixed-in <n> [SHA...] [--drop SHA...]", file=sys.stderr); sys.exit(1)
    n = ident(rest[0])
    add, drop, into = [], [], None
    for w in rest[1:]:
        if w == "--drop":
            into = drop
            continue
        (into if into is not None else add).extend(c for c in w.split(",") if c.strip())
    if add or drop:
        behind(n, None, None, None)
        r = bugs.fixed_by(proj, n, add=add, drop=drop, by=SESSION)
        need(r)
        b = r.get("bug") or {}
    else:
        b = next((x for x in (bugs.load()["projects"].get(proj) or []) if x.get("id") == n), None) or {}
    have = b.get("commits") or []
    print(f"{B(n)} fixed in {', '.join(have)}" if have else f"{B(n)} names no commit that fixed it")
elif op == "pending":
    # The tracker's half of what is waiting for the operator (roadmap #27).
    rs = pending.listing(proj, "bugs")
    if not rs:
        print(f"nothing from the tracker is waiting for approval on {proj}")
    for r in rs:
        when = time.strftime("%d %b %H:%M", time.localtime(r.get("at", 0)))
        tag = B(r["number"]) if r.get("number") is not None else ""
        lead = "  ↳ " if r.get("after") is not None else "  "
        print(f"{lead}{when}  {tag:<5} {r.get('summary', '')}")
    print(f"  (this space's setting for new bug reports from a session: "
          f"{pending.mode(proj, 'bugs')})")
elif op in ("history", "log"):
    # The same filters `aerie roadmap history` takes, because whoever learned one
    # should not have to learn the other. `aerie history` merges all four.
    limit, since, find = histflags.read(rest, "bug history")
    h = bugs.history(proj, limit=limit, since=since, find=find)
    if not h:
        print(f"nothing in {proj}'s tracker matches that")
    for e in h:
        when = time.strftime("%d %b %H:%M", time.localtime(e.get("at", 0)))
        print(f"  {when}  {dash.wrote(e):>6}  {e.get('act', ''):<9}"
              f"  {B(e.get('id'))}  {e.get('text', '')}")
        if e.get("note"):
            print(f"{'':>30}note: {e['note']}")
        if e.get("approved"):
            print(f"{'':>30}approved by the operator")
elif op == "--prompt":
    sys.stdout.write(bugs.prompt(proj))
else:
    print("usage: aerie bug [list|all|show N|find TEXT|begin|commit|revert|add TITLE [--sev S] [--area ..] [--here] "
          "[--repro ..]|note N TEXT|edit N FIELD TEXT|fix N [N...] [NOTE] [--commit SHA]|fixed-in N [SHA...] [--drop SHA]|"
          "wontfix N [WHY]|na N [WHY]|reopen N|rm N [WHY]|pending|"
          "history [-n N] [--since D] [--find TEXT]]", file=sys.stderr)
    sys.exit(1)
