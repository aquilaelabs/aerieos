"""Behind `aerie rules` (cmd_rules in bb): the house rules, the operator's on
the Briefing tab and a session's own through add, edit and rm here, read
and written through dashboard/rules.py, which holds the ownership and the
log.

Arguments: rules.py's path, the project, then the words of the verb
(list, --prompt, --json, add, edit, rm, history, ...); --global anywhere
asks about the rules that apply to every project. DASHBOARD_STATE says
where the notebook's files are and AERIE_ACCOUNT_UID which seat this
session sits in.
"""
import json
import os
import sys
import time

import dash
import histflags
from say import SAY, held as end_held, need

reg = dash.load("rules", dash.beside(sys.argv[1]))
# What a record stores for a change a session made (agents.py SESSION_WORD).
SESSION = reg.agents.SESSION_WORD
statefile = dash.statefile(dash.beside(sys.argv[1]))

_rules_state = os.environ.get("DASHBOARD_STATE", "/config")
reg.configure(write_json=statefile.write_json, state=_rules_state,
              actor=lambda: dash.account_name(_rules_state))

proj, argv = sys.argv[2], sys.argv[3:]
# `--global` is the rules that apply to EVERY project. Reading one is
# anybody's; writing one is refused by rules.py itself, because the key is the
# global one and everything bb writes is a session's.
if "--global" in argv:
    argv = [a for a in argv if a != "--global"]
    proj = reg.GLOBAL
# `--format json|yaml|markdown` on a list or a show, and `--json` for the
# first, as on every verb. `--effective` is the plain list aerie rules check
# reads on a node. A command from before that asked for the list with
# --json: relayed from one (a session API under 2, which the relay hands on
# in AERIE_CLI_API), --json is still that list.
_old_reader = os.environ.get("AERIE_RELAYED") == "1" and (os.environ.get("AERIE_CLI_API") or "1").strip() in ("", "0", "1")
if "--effective" in argv or ("--json" in argv and _old_reader):
    fmt, argv = "text", ["--effective"] + [a for a in argv if a not in ("--json", "--effective")]
else:
    fmt, argv = dash.format_flag(argv)
op = argv[0] if argv else "list"
rest = argv[1:]
_records = dash.load("records", dash.beside(sys.argv[1]))


def dump_rules(rs):
    sys.stdout.write(_records.dump(_records.document("rules", rs, proj), fmt))
import pending  # noqa: E402 (rules.py put its directory on sys.path)

# What bb-tty puts in front of a session. Empty output and status 0 when
# there are no rules, so the caller can test it with `[ -z ]`.
# The flags each verb takes, and one reader of its words: an unknown flag,
# or a known one with no value after it, is refused rather than kept as the
# rule's words ('aerie rules add foo text --file x' stored "text --file x");
# after -- every word is the rule's.
RULE_FLAGS = ("--files", "--words", "--doc", "--check", "--refuse", "--replaces", "--why")


def rule_words(words, usage):
    said, flags, i, plain, last = [], {}, 0, False, ""
    while i < len(words):
        w = words[i]
        if not plain and w == "--":
            plain, i = True, i + 1
            continue
        if not plain and w.startswith("--"):
            if w not in RULE_FLAGS:
                sys.exit(f"{SAY} ERROR: aerie rules does not take {w}; it takes {', '.join(RULE_FLAGS)}\n{usage}")
            if i + 1 >= len(words):
                sys.exit(f"{SAY} ERROR: {w} needs its value after it\n{usage}")
            if said and not flags:
                last = w
            flags[w[2:]], last = words[i + 1], last and w
            i += 2
            continue
        # The rule's words said already and one more behind a flag's value: a
        # list written with spaces, whose second word went into the rule.
        if last and not plain:
            sys.exit(f"{SAY} ERROR: {last} takes one value, and {w} came after it: quote a list, {last} \"{flags[last[2:]]} {w}\"\n{usage}")
        said.append(w)
        i += 1
    return " ".join(said), flags


if op == "--prompt":
    b = reg.block(proj)
    if b:
        print(b)
elif op == "--effective":
    print(json.dumps(reg.effective(proj)))
elif op == "show":
    if not rest:
        sys.exit("usage: aerie rules show <name>")
    want = rest[0].strip().lower()
    for r in reg.effective(proj):
        if r["name"] == want:
            if fmt != "text":
                dump_rules([r]); break
            print(r["text"])
            if r.get("doc"):
                print(f"\ndefined in full in {r['doc']}")
            if r.get("check"):
                print(f"checked by: {r['check']}   (aerie rules check {r['name']})")
            if r.get("refuse"):
                print("refuses: " + ", ".join(r["refuse"]))
            if r.get("replaces"):
                print(f"in place of the global rule {r['replaces']}")
            if r.get("why"):
                print(f"\nwhy: {r['why']}")
            break
    else:
        for g in reg.ALWAYS:
            if g["name"] == want:
                print(g["text"] + "\nrefuses: " + ", ".join(g["refuse"])
                      + "\n(the briefing's, refused in every space)")
                break
        else:
            names = ", ".join(r["name"] for r in reg.effective(proj)) or "none"
            sys.exit(f"{SAY} ERROR: no rule called {want} here; this space has: {names}")
elif op == "add":
    if len(rest) < 2:
        sys.exit('usage: aerie rules add <name> "the rule" [--files GLOB,...] [--words W,...] '
                 '[--refuse "CMD, CMD"] [--replaces GLOBAL-RULE] [--why "..."]')
    name = rest[0]
    text, f = rule_words(rest[1:], 'usage: aerie rules add <name> "the rule" [--files GLOB,...] [--words W,...] '
                                   '[--doc PATH] [--check CMD] [--refuse "CMD, CMD"] [--replaces GLOBAL-RULE] [--why "..."]')
    r = reg.add(proj, name, text, paths=f.get("files", ""), words=f.get("words", ""), by=SESSION,
                doc=f.get("doc", ""), check=f.get("check", ""), refuse=f.get("refuse", ""),
                replaces=f.get("replaces", ""), why=f.get("why", ""))
    need(r)
    if r.get("held"):
        end_held(f"held for approval as the rule {r['held']['number']}: it takes "
                 "effect when the operator approves it on the notebook"
                 + (" (one that takes a global rule's place is a person's to land, whatever this space's dial says)"
                    if f.get("replaces") else "")
                 + ". `aerie rules pending` lists what is waiting; you are told on a later turn what "
                 "they decided")
    print(f"added {r['rule']['name']}: yours, marked as a session's on the "
          "Briefing tab, and in front of every session started here")
elif op == "edit":
    if len(rest) < 2:
        sys.exit('usage: aerie rules edit <name> "what it should say now"')
    usage = ('usage: aerie rules edit <name> "what it should say now" [--doc PATH] [--check CMD] '
             '[--files GLOB,...] [--words W,...] [--refuse "CMD, CMD"] [--replaces GLOBAL-RULE] [--why "..."]')
    text, f = rule_words(rest[1:], usage)
    held = pending.held(proj, "rules", rest[0].strip().lower())
    if held is not None:
        # Reworded before it was even approved: the rewording rides behind
        # the held rule, so the operator reads both and the final wording wins.
        # Its words alone: a flag is not a rewording, and was joined into one.
        if f or not text:
            sys.exit(f"{SAY} ERROR: the rule {rest[0]} is waiting for approval; reword it with its "
                     "words alone, and change its flags once it has landed")
        r = pending.hold(proj, "rules", "edit",
                         {"name": held["number"], "text": text},
                         f"reword {held['number']}: {text}",
                         number=held["number"], after=held["id"])
        need(r)
        end_held(f"held behind the rule {held['number']}: it lands with it when the "
                 "operator approves it, and goes if they deny it")
    # `edit NAME "text"`, or `edit NAME --doc PATH --check CMD --files ... --words ...`
    # leaving the words alone; "" clears a flag.
    flags = {{"files": "paths"}.get(k, k): v for k, v in f.items()}
    if not text and not flags:
        sys.exit(usage)
    r = reg.edit(proj, rest[0], text=text or None, by=SESSION, **flags)
    need(r)
    if r.get("held"):
        end_held(f"held for approval: {rest[0]} taking a global rule's place is a person's to land, whatever "
                 "this space's dial says. Nothing of this edit has changed until they approve it on the "
                 "notebook; `aerie rules pending` lists what is waiting")
    print(f"reworded {rest[0]}" if text else f"updated {rest[0]}: {', '.join(flags)}")
elif op == "rm":
    if not rest:
        sys.exit('usage: aerie rules remove <name> ["why it went"]')
    if pending.held(proj, "rules", rest[0].strip().lower()) is not None:
        sys.exit(f"{SAY} ERROR: the rule {rest[0]} is still waiting for the "
                 "operator's approval; there is nothing to drop yet. `aerie rules pending`")
    r = reg.remove(proj, rest[0], why=histflags.reason(rest[1:]), by=SESSION)
    need(r)
    print(f"dropped {r['removed']}")
elif op == "pending":
    # The rules' half of what is waiting for the operator (roadmap #27).
    rs = pending.listing(proj, "rules")
    if not rs:
        print(f"no rule is waiting for approval on {proj}")
    for r in rs:
        when = time.strftime("%d %b %H:%M", time.localtime(r.get("at", 0)))
        lead = "  ↳ " if r.get("after") is not None else "  "
        print(f"{lead}{when}  {r.get('summary', '')}")
    print(f"  (this space's setting for new rules from a session: "
          f"{pending.mode(proj, 'rules')})")
elif op == "history":
    limit, since, find = histflags.read(rest, "rules history")
    rows = reg.history(proj, limit=limit, since=since, find=find)
    if not rows:
        print("nothing has changed the rules here yet" if not (since or find) else "nothing in the rules' log matches that")
    for e in rows:
        when = time.strftime("%d %b %H:%M", time.localtime(e.get("at", 0)))
        print(f"  {when}  {dash.wrote(e):>6}  {e.get('act', ''):<7} "
              f"{e.get('name', '')}  {e.get('text', '')[:60]}" + (f"  [{e['eid']}]" if e.get("eid") else ""))
        for k in ("was", "why"):
            if e.get(k):
                print(f"{'':>32}{k}: {e[k][:60]}")
        if e.get("approved"):
            print(f"{'':>32}approved by the operator")
elif op == "list":
    rs = reg.effective(proj)
    if fmt != "text":
        dump_rules(rs); sys.exit(0)
    if not rs:
        print("no house rules on this space yet. The operator writes them on "
              "the notebook's Briefing tab; `aerie rules add NAME \"...\"` leaves "
              "one of yours there, marked as a session's.")
        sys.exit(0)
    p = reg.payload(proj)
    print(f"{p['standing']} standing, {p['conditional']} conditional; "
          f"{p['chars']} characters in front of every session here")
    # The name column is as wide as the longest name: a fixed 22 ran
    # no-credentials-in-the-repo straight into its text.
    w = max([22] + [len(r['name']) + 1 for r in rs])
    for r in rs:
        when = ""
        if reg.conditional(r):
            bits = list(r.get("paths") or []) + list(r.get("words") or [])
            when = "  [" + ", ".join(bits[:4]) + ("…" if len(bits) > 4 else "") + "]"
        first = (r["text"].strip().splitlines() or [""])[0]
        mine = "*" if r.get("by") == SESSION else " "
        frame = ((" [global]" if r.get("scope") == "global" else "")
                 + (" [doc]" if r.get("doc") else "") + (" [check]" if r.get("check") else "")
                 + (" [refuses]" if r.get("refuse") else "")
                 + (f" [for {r['replaces']}]" if r.get("replaces") else ""))
        print(f" {mine}{r['name']:<{w}}{first[:60]}{when}{frame}")
    print("\n`aerie rules show <name>` for one in full. A * is one a session "
          "wrote: yours to `edit` or `rm`. The rest are the operator's: read "
          "them, and say in your reply if one looks wrong.")
else:
    print(f"{SAY} ERROR: aerie rules has no {op}: it takes list, show, add, edit, remove, pending, history", file=sys.stderr)
    sys.exit(1)
