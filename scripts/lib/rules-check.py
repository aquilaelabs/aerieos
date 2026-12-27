"""Behind `aerie rules check` (cmd_rules in bb): each rule's check command, run
HERE in this tree on whichever machine the session is on.
The rules themselves arrive in the file RULES_JSON_FILE names (or in
RULES_JSON itself, for a short list), from `aerie rules --effective`,
which a node relays; this needs neither /config nor rules.py, only git,
the tree and the command. A controller that answered with the rules'
document instead is read by its records.

Arguments: the project's tree, then a rule's name, --all, or nothing for
the rules whose paths this tree has changed under.

A check that begins `touched:` is held to its rule's files in a gate: aerie
tests preflight lists it (--names --touched FILE...) only when the change
touches one of them, so a check that costs minutes (an app's own test task)
is paid by the changes it is about and by no other. Asked for by name, with
--all, or by the hand-back's own run over what the tree changed, it runs as
any check does.
"""
import fnmatch
import json
import os
import subprocess
import sys
from say import SAY

tree, argv = sys.argv[1], sys.argv[2:]
if os.environ.get("RULES_JSON_FILE"):
    with open(os.environ["RULES_JSON_FILE"], encoding="utf-8") as f:
        rules = json.loads(f.read() or "[]")
else:
    rules = json.loads(os.environ.get("RULES_JSON") or "[]")
if isinstance(rules, dict):
    rules = rules.get("records") or []


def patch_scope(files):
    """A patch line's own rules: a rule named patch, or
    patch-SOMETHING, says in its paths what a patch release may not change
    (a migration, the API, a dependency's lock file), and aerie tests preflight
    on a branch whose line is X.Y.Z with Z above 0 fails on any of the files
    it changed under one. Returns the exit code."""
    bad = 0
    for r in rules:
        name = str(r.get("name") or "")
        if name != "patch" and not name.startswith("patch-"):
            continue
        hit = [f for f in files if covers(r, f)]
        if hit:
            bad = 1
            print(f"  FAIL  {name}: a patch line may not change {', '.join(hit[:8])}"
                  + (f" and {len(hit) - 8} more" if len(hit) > 8 else "") + f"\n        {r.get('text') or ''}")
        else:
            print(f"  PASS  {name}")
    if not bad and not any(str(r.get("name") or "") == "patch" or str(r.get("name") or "").startswith("patch-") for r in rules):
        print("  no patch rule here: aerie rules add patch \"...\" --files GLOBS says what a patch may not change")
    return bad
TOUCHED = "touched:"


def held_to_files(r):
    """Whether the rule's check is a gate's only for a change to its files."""
    return str(r.get("check") or "").lstrip().startswith(TOUCHED)


def command(r):
    """The shell line of a rule's check, without the word that holds it to
    its files."""
    c = str(r.get("check") or "").strip()
    return c[len(TOUCHED):].strip() if c.startswith(TOUCHED) else c


def covers(r, path):
    for pat in r.get("paths") or []:
        pat = pat.strip().rstrip("/")
        if pat and (fnmatch.fnmatch(path, pat) or path == pat or path.startswith(pat + "/")):
            return True
    return False


if argv and argv[0] == "--names":
    # The names of this repository's rules that carry a check, one a line:
    # what aerie tests preflight runs, so a repository is gated by its own
    # rules and never by another's names. With --touched and the files a
    # change touches, a check held to its rule's files is named only where
    # one of them is touched; one whose rule names no files is never held.
    touched = argv[2:] if argv[1:2] == ["--touched"] else None
    print("\n".join(str(r.get("name")) for r in rules if command(r) and r.get("name")
                    and (touched is None or not held_to_files(r) or not r.get("paths") or any(covers(r, f) for f in touched))))
    sys.exit(0)
if argv and argv[0] == "--patch":
    # The files a patch line's branch changed, judged by patch_scope once
    # covers() is defined below.
    PATCH_FILES = argv[1:]
else:
    PATCH_FILES = None
want = argv[0] if argv and argv[0] not in ("--all", "--patch") else None
everything = "--all" in argv or want is not None


def changed():
    """What this tree has changed: the diff against HEAD plus untracked files."""
    out = set()
    for cmd in (["git", "diff", "--name-only", "HEAD"],
                ["git", "ls-files", "--others", "--exclude-standard"]):
        try:
            r = subprocess.run(cmd, cwd=tree, capture_output=True, text=True, timeout=30)
            out |= {ln.strip() for ln in r.stdout.splitlines() if ln.strip()}
        except (OSError, subprocess.SubprocessError):
            pass
    return sorted(out)


if PATCH_FILES is not None:
    sys.exit(patch_scope(PATCH_FILES))
due = [r for r in rules if command(r) and (want is None or r.get("name") == want)]
if want is not None and not due:
    sys.exit(f"{SAY} ERROR: no rule called {want} carries a check")
if not everything:
    files = changed()
    due = [r for r in due if not r.get("paths") or any(covers(r, f) for f in files)]
    if not due:
        print("nothing changed here that a rule's check covers")
        sys.exit(0)
rc = 0
for r in due:
    print(f"== {r['name']}: {command(r)}")
    sys.stdout.flush()
    try:
        # A rule's check is a shell line its author wrote, run in the session's
        # own tree as the session: a shell is what it asks for.
        res = subprocess.run(command(r), shell=True, cwd=tree, timeout=3600)  # nosemgrep: python.lang.security.audit.subprocess-shell-true.subprocess-shell-true
        code = res.returncode
    except subprocess.TimeoutExpired:
        print("  timed out after an hour"); code = 124
    except OSError as e:
        print(f"  could not run: {e}"); code = 126
    print(f"  {'PASS' if code == 0 else 'FAIL'}  {r['name']} (exit {code})")
    rc = rc or code
sys.exit(rc)
