"""Behind three of `aerie lint`'s own checks (cmd_lint in bb): whether this
project's workflows pin its node's runner, whether an XML file is
well-formed, and whether the container's settings agree across compose,
.env.example, the Unraid template and docs/reference.md.

The first argument is the check. `runner` takes nodes.py's path and the
project's node, with DASHBOARD_STATE saying where the store is; `xml`
takes the file; `settings` takes nothing and reads the four files from the
repository's top, which is where every check runs from, wherever inside the
repository it was started. Each prints its lines and exits non-zero on a
failure.
"""
import json
import os
import pathlib
import re
import sys
# The XML read here is this repository's own (the Unraid template, the
# workflows): no input from outside, so defusedxml would guard nothing.
import xml.dom.minidom  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml
import xml.etree.ElementTree as ET  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml
import xml.parsers.expat  # nosemgrep: python.lang.security.use-defused-xml.use-defused-xml

import dash

verb, args = (sys.argv[1], sys.argv[2:]) if len(sys.argv) > 1 else ("", [])


def newest_release(tags):
    """The newest of these vX.Y.Z and vX.Y.Z-NAME.N tags: by its numbers, a
    release above every pre-release that leads to it. git's own version
    sort puts v0.9.0-dev.5341 above v0.9.0, so once 0.9.0 was tagged the
    checks that compare against the newest release would have kept reading
    a dev tag (the audit of 13 Nov). "" when none of them is a version."""
    def key(t):
        m = re.fullmatch(r"v(\d+)\.(\d+)\.(\d+)(?:-([a-z][a-z0-9]*)\.(\d+))?", t)
        if not m:
            return None
        x, y, z, name, n = m.groups()
        return (int(x), int(y), int(z), 0 if name else 1, int(n or 0))
    known = [(key(t), t) for t in tags if key(t) is not None]
    return max(known)[1] if known else ""


def runner():
    nodes = dash.load("nodes", dash.beside(args[0]))
    try:
        nodes.db.open_readonly(os.environ["DASHBOARD_STATE"])
        label = nodes.node_runner_label(args[1])
    except Exception:
        label = ""
    if label:
        # runs-on lines that name self-hosted and NOT this node. A hosted runner
        # (ubuntu-latest) is a deliberate choice and none of this applies to it.
        loose = []
        for f in sorted(pathlib.Path(".github/workflows").glob("*.y*ml")):
            for i, line in enumerate(f.read_text(errors="replace").splitlines(), 1):
                m = re.match(r"\s*runs-on:\s*(.+?)\s*$", line)
                if not m:
                    continue
                v = m.group(1)
                # An expression is a deliberate choice of runner made at
                # dispatch (the smoke test does exactly this), so it is not a
                # workflow that forgot to pin.
                if "self-hosted" in v and label not in v and "${{" not in v:
                    loose.append(f"{f.name}:{i}")
        if loose:
            print(f"  [note] this project's node is {label}, and "
                  f"{len(loose)} workflow job{'s' if len(loose) > 1 else ''} "
                  f"do{'' if len(loose) > 1 else 'es'} not pin it "
                  f"({', '.join(loose[:6])}{', …' if len(loose) > 6 else ''})")
            print("         their runs-on matches every AerieOS runner, so GitHub sends the")
            print("         job to whichever is idle, which may be a machine without the")
            print("         toolchain. To land on this space's node:")
            print(f"           runs-on: [self-hosted, {label}]")


# A hosted runner named by a moving label: GitHub repoints ubuntu-latest at a
# new release on its own date (Ubuntu 26 from 19 Oct 2026), and a workflow
# that built yesterday fails tomorrow with nothing in the repository changed.
# A pinned image moves only when somebody moves it, in a commit.
PINNED = {"ubuntu": "ubuntu-24.04", "windows": "windows-2025", "macos": "macos-15"}


def hosted():
    strict = "--strict" in args
    found = []
    for f in sorted(pathlib.Path(".github/workflows").glob("*.y*ml")):
        for i, line in enumerate(f.read_text(errors="replace").splitlines(), 1):
            m = re.match(r"\s*runs-on:\s*(.+?)\s*(#.*)?$", line)
            if not m or "${{" in m.group(1):
                continue
            for os_ in re.findall(r"\b(ubuntu|windows|macos)-latest\b", m.group(1)):
                found.append((f"{f.name}:{i}", f"{os_}-latest", PINNED[os_]))
    if not found:
        print("  [ok]   every hosted job names a pinned image")
        sys.exit(0)
    tag = "[FAIL]" if strict else "[note]"
    for where, label, pin in found:
        print(f"  {tag} {where} runs on {label}, which GitHub moves to a new release on its own date;"
              f" runs-on: {pin} moves only when a commit moves it")
    sys.exit(1 if strict else 0)


def pinned():
    """Every action a workflow uses is named by its commit:
    `uses: owner/action@v4` runs whatever its publisher points v4 at
    that day, in jobs that hold the release key and may write packages and
    releases. A note in any project, a failure in this one (--strict)."""
    strict = "--strict" in args
    found = []
    for f in sorted(pathlib.Path(".github/workflows").glob("*.y*ml")):
        for i, line in enumerate(f.read_text(errors="replace").splitlines(), 1):
            m = re.match(r"\s*-?\s*uses:\s*([^\s#]+)", line)
            if not m or m.group(1).startswith(("./", "docker://")):
                continue
            name, _, ref = m.group(1).partition("@")
            if not re.fullmatch(r"[0-9a-f]{40}", ref):
                found.append((f"{f.name}:{i}", name, ref or "no version"))
    if not found:
        print("  [ok]   every action is pinned by its commit")
        sys.exit(0)
    tag = "[FAIL]" if strict else "[note]"
    for where, name, ref in found:
        print(f"  {tag} {where} uses {name} at {ref}, which its publisher can move;"
              f" name the commit (uses: {name}@<40 hex>   # the version) so it moves only in a commit here")
    sys.exit(1 if strict else 0)


def xml_():
    try:
        xml.dom.minidom.parse(args[0])
    except xml.parsers.expat.ExpatError as e:
        raise SystemExit(f'  {e}') from None


def layout():
    """docs/layout.md names every tracked file: a row is a path, a
    directory (which covers what is under it only when nothing beneath it
    is listed) or a glob, and a tracked file no row names fails. A tree
    that grows a module the page does not name is a newcomer's dead end."""
    import fnmatch
    import subprocess
    try:
        lay = open("docs/layout.md", encoding="utf-8").read().split("```")[1].splitlines()
    except (OSError, IndexError):
        print("  [FAIL] docs/layout.md has no code block to read")
        return 1
    rows, stack = [], []
    for ln in lay:
        m = re.match(r"^(\s*)([A-Za-z0-9_.\-/*]+)", ln)
        if not m or not ln.strip():
            continue
        ind, tok = len(m.group(1)), m.group(2)
        while stack and stack[-1][0] >= ind:
            stack.pop()
        path = (stack[-1][1] if stack else "") + tok
        if tok.endswith("/"):
            stack.append((ind, path))
        rows.append(path)
    leaf_dirs = {r for r in rows if r.endswith("/") and not any(x != r and x.startswith(r) for x in rows)}
    tracked = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=False).stdout.split()
    if not tracked:
        print("  [skip] not a git checkout, so nothing to hold the page to")
        return 0

    def named(f):
        return any(r == f or (r in leaf_dirs and f.startswith(r)) or ("*" in r and fnmatch.fnmatch(f, r))
                   for r in rows)
    miss = [f for f in tracked if not named(f)]
    if miss:
        print(f"  [FAIL] {len(miss)} tracked file(s) docs/layout.md does not name: " + " ".join(miss[:12])
              + (" ..." if len(miss) > 12 else ""))
        return 1
    print(f"  [ok]   docs/layout.md names every one of the {len(tracked)} tracked files")
    return 0


def settings():
    compose = open("docker-compose.yml").read()
    # The controller's own service only: the lab's services carry their own.
    svc = compose.split("\n  aerie-workshop:", 1)[1]
    svc = re.split(r"\n  [a-z][a-z0-9_-]*:\s*\n", svc, maxsplit=1)[0]
    env = {}
    for m in re.finditer(r"^\s+([A-Z][A-Z0-9_]+):\s*\$\{([A-Z][A-Z0-9_]+)(?::?-([^}]*))?\}", svc, re.M):
        if m.group(1) == m.group(2):
            env[m.group(1)] = m.group(3) or ""
    example = {}
    for ln in open(".env.example"):
        m = re.match(r"^#?\s*([A-Z][A-Z0-9_]+)=(.*)$", ln.rstrip("\n"))
        if m:
            example[m.group(1)] = m.group(2).strip()
    root = ET.parse("platforms/unraid/aerie-workshop.xml").getroot()
    tmpl = {c.get("Target"): c.get("Default") or "" for c in root.iter("Config") if c.get("Type") == "Variable"}
    paths = {c.get("Target"): c.get("Default") or "" for c in root.iter("Config") if c.get("Type") == "Path"}
    # A row may name two at once, `PUID` / `PGID` | `99` / `100`, paired in order.
    readme = {}
    for m in re.finditer(r"^\|\s*((?:`[A-Z][A-Z0-9_]+`(?:\s*/\s*)?)+)\s*\|\s*([^|]*)\|", open("docs/reference.md").read(), re.M):
        names = re.findall(r"`([A-Z][A-Z0-9_]+)`", m.group(1))
        defs = [x.strip().strip("`") for x in m.group(2).split(" / ")] if len(names) > 1 else [m.group(2).strip().strip("`")]
        for i, n in enumerate(names):
            readme[n] = defs[i] if i < len(defs) else ""
    bad = []
    for v, d in sorted(env.items()):
        if v not in example:
            bad.append(f"{v} is passed by compose and missing from .env.example")
        elif example[v] != d:
            bad.append(f"{v}: compose defaults to {d!r}, .env.example says {example[v]!r}")
        if v not in tmpl:
            bad.append(f"{v} is passed by compose and missing from the Unraid template")
        elif tmpl[v] != d:
            bad.append(f"{v}: compose defaults to {d!r}, the Unraid template to {tmpl[v]!r}")
        if v not in readme:
            bad.append(f"{v} is passed by compose and missing from docs/reference.md")
        elif readme[v] != d and not (d == "" and readme[v] in ("*(none)*", "*(empty)*")):
            bad.append(f"{v}: compose defaults to {d!r}, docs/reference.md to {readme[v]!r}")
    for v in sorted(set(tmpl) - set(env)):
        bad.append(f"{v} is in the Unraid template and compose does not pass it")
    # A bare-metal install's env file: every setting compose passes is
    # in its template, at the same default, but those the template names as
    # the container's alone; and every name the template sets is in the
    # reference, as compose's are.
    bare = open("config/controller.env").read()
    bkeys = dict(re.findall(r"^([A-Z][A-Z0-9_]+)=(.*)$", bare, re.M))
    alone = re.search(r"Not here, the container's alone: ([A-Z_ ]+)", bare)
    alone = set(alone.group(1).split()) if alone else set()
    for v, d in sorted(env.items()):
        if v in alone:
            continue
        if v not in bkeys:
            bad.append(f"{v} is passed by compose and missing from config/controller.env (a bare-metal install's)")
        elif bkeys[v].strip('"') != d:
            bad.append(f"{v}: compose defaults to {d!r}, config/controller.env to {bkeys[v]!r}")
    for v in sorted(set(bkeys) - set(readme)):
        bad.append(f"{v} is in config/controller.env and missing from docs/reference.md")
    for target, d in sorted(paths.items()):
        m = re.search(r"^\s*#?\s*-\s*\"?(?:\$\{[A-Z_]+:-([^}]*)\}([^:\"]*)|([^:\"$ ]+)):" + re.escape(target) + r"(?::r[ow])?\"?\s*$",
                      svc, re.M)
        if not m:
            continue
        cd = (m.group(1) + m.group(2)) if m.group(1) is not None else m.group(3)
        if d and cd != d:
            bad.append(f"{target}: the Unraid template mounts {d!r}, compose {cd!r}")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print(f"  [ok]   {len(env)} settings and {len(paths)} paths agree across compose, .env.example, the template, a bare-metal install's env file and the reference")
    sys.exit(1 if bad else 0)


def _words(text):
    return re.findall(r"[a-z0-9][a-z0-9'-]*", text.lower())


def _shingles(text, n=8):
    w = _words(text)
    return {" ".join(w[i:i + n]) for i in range(max(0, len(w) - n + 1))}


# History in an instruction: a date, a bug or roadmap number of two digits
# or more (R4 and B7 are the examples the verbs are shown with), "bug 13",
# or an attribution to the operator. The why lives in docs/decisions.md
# and aerie rules show; the prompt carries the instruction.
HISTORY = re.compile(r"\b\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)\b"
                     r"|\b[BR]\d{2,4}\b|\b(?:bug|roadmap|issue) #?\d+\b|\(the operator,|\bthe operator, \d")
SHINGLE = 8


def channels():
    """CLAUDE.md describes the tree, the briefing the machine and the shipped
    rules the obligations: a sentence CLAUDE.md shares with the
    briefing or a shipped rule reaches every session twice, and history in
    either is paid for on every conversation."""
    bad = []
    claude = open("CLAUDE.md").read()
    brief = re.sub(r"<!--.*?-->", "", open("config/templates/briefing.md").read(), flags=re.S)
    # The tree being linted, not the copy of bb this runs from: on a node
    # that copy is the bundle, which carries no rules.py.
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "dashboard"))
    import rules                                                    # noqa: E402
    sources = [("the briefing", brief)] + [(f"the shipped rule {r['name']}", r["text"])
                                           for r in rules.BUILTIN + rules.ALWAYS]
    said = {}
    for name, text in sources:
        for s in _shingles(text):
            said.setdefault(s, name)
    seen = set()
    for i, line in enumerate(claude.split("\n"), 1):
        for s in _shingles(line):
            if s in said and i not in seen:
                seen.add(i)
                bad.append(f"CLAUDE.md:{i} says what {said[s]} says: \"{s}...\"")
                break
    for path, text in (("CLAUDE.md", claude), ("config/templates/briefing.md", brief)):
        for i, line in enumerate(text.split("\n"), 1):
            m = HISTORY.search(line)
            if m:
                bad.append(f"{path}:{i} carries history in an instruction ({m.group(0)!r}): it belongs in docs/decisions.md or a rule's why")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print("  [ok]   CLAUDE.md, the briefing and the shipped rules each say their own, with no history in the prompt")
    sys.exit(1 if bad else 0)


# What a release has run on somebody's /config: the database's schema
# files and the JSON stores' migrations. An install that ran one never runs
# it again, so an edit reaches only the installs that had not, and the two
# kinds then differ in a way no later migration can know about.
SHIPPED = ("scripts/dashboard/migrations", "scripts/dashboard/statemigrations")


def _state_floor():
    """stateversion.SUPPORTED_FROM, read off the file: a state migration
    numbered at or under it never runs, so it may leave the tree."""
    m = re.search(r"^SUPPORTED_FROM = (\d+)$", pathlib.Path("scripts/dashboard/stateversion.py").read_text(), re.M)
    return int(m.group(1)) if m else 0


def formats():
    """Every manifest kept for a pack format that the newest release
    tag carried is in the tree byte-for-byte: a manifest a release read is
    what later builds must still read, so the proof is never rewritten to
    fit a change. A new manifest, and a new format's folder, are free."""
    import subprocess

    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, check=False)
    # ...and the same for the bundles and the sealed value each release
    # keeps (unit/keptbundles): what a release wrote is opened for good.
    where = ("scripts/dashboard/unit/packformat", "scripts/dashboard/unit/keptbundles")
    tag = newest_release(git("tag", "-l", "v[0-9]*").stdout.decode().split())
    tags = [tag] if tag else []
    names = list(filter(None, git("ls-tree", "-r", "--name-only", tags[0], "--", *where).stdout.decode().split("\n"))) if tags else []
    if not names:
        print("  [ok]   no release has carried a kept manifest yet")
        sys.exit(0)
    bad = []
    for path in names:
        try:
            now = pathlib.Path(path).read_bytes()
        except OSError:
            bad.append(f"{path} was kept in {tags[0]} and is gone: a format a release read is read for good")
            continue
        if now != git("show", f"{tags[0]}:{path}").stdout:
            bad.append(f"{path} was kept in {tags[0]} and has changed: a kept manifest or bundle is never edited; "
                       "what a change needs goes in a new format's, or a new release's, folder")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print(f"  [ok]   every one of the {len(names)} manifest(s) and bundle(s) kept in {tags[0]} is unchanged")
    sys.exit(1 if bad else 0)


def shipped():
    """Every migration present at the newest release tag (v*) is in the tree
    byte-for-byte, but a state migration at or under the state floor, which no
    install this build starts on runs. No tag yet, nothing shipped: it
    passes, and says so."""
    import subprocess

    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, check=False)
    tag = newest_release(git("tag", "-l", "v[0-9]*").stdout.decode().split())
    if not tag:
        print("  [ok]   no release tag yet, so no migration has shipped")
        sys.exit(0)
    bad = []
    # migrations/ is the schema every supported install has: a later
    # change to it is a numbered migration in statemigrations/, in the one
    # sequence with /config's.
    for f in sorted(pathlib.Path("scripts/dashboard/migrations").glob("*.sql")):
        if f.name[:4].isdigit() and int(f.name[:4]) > 10:
            bad.append(f"{f} is a new schema file: a change to the database is statemigrations/NNNN_name.sql, "
                       "numbered with the others")
    names = git("ls-tree", "-r", "--name-only", tag, "--", *SHIPPED).stdout.decode().split("\n")
    for path in filter(None, names):
        then = git("show", f"{tag}:{path}").stdout
        try:
            now = pathlib.Path(path).read_bytes()
        except OSError:
            num = pathlib.Path(path).name[:4]
            if path.startswith("scripts/dashboard/statemigrations/") and num.isdigit() and int(num) <= _state_floor():
                continue
            bad.append(f"{path} shipped in {tag} and is gone")
            continue
        if now != then:
            bad.append(f"{path} shipped in {tag} and has changed: a shipped migration is never edited; "
                       "put the change in a new one")
    # From 1.0 the state floor does not rise within a major: any 1.x updates
    # to any later 1.x in one step, and a backup made by any 1.x opens in
    # any later one. Held against the floor the major's first release
    # shipped; before that release is tagged there is nothing to hold.
    try:
        major = int(pathlib.Path("VERSION").read_text().strip().split(".")[0])
    except (OSError, ValueError):
        major = 0
    if major >= 1:
        first = f"v{major}.0.0"
        then = git("show", f"{first}:scripts/dashboard/stateversion.py")
        m = re.search(r"^SUPPORTED_FROM = (\d+)$", then.stdout.decode(errors="replace"), re.M) if then.returncode == 0 else None
        if m and _state_floor() > int(m.group(1)):
            bad.append(f"the state floor is {_state_floor()} and {first} shipped {m.group(1)}: it does not rise within a major, "
                       f"so every {major}.x still updates to this build in one step; it moves at {major + 1}.0.0")
    # A patch carries no migration: migrations number in one sequence
    # across releases, and a 0.6.2 taking the next number would collide with
    # the one the 0.7.0 branch already holds. The branch's line is aerie version
    # line's (its git config, else a branch named for a version).
    br = git("rev-parse", "--abbrev-ref", "HEAD").stdout.decode().strip()
    ln = git("config", f"branch.{br}.bbline").stdout.decode().strip() if br and br != "HEAD" else ""
    if not re.fullmatch(r"\d+\.\d+\.\d+", ln):
        m = re.search(r"(?:^|/)v?(\d+\.\d+\.\d+)$", br or "")
        ln = m[1] if m else ""
    if ln and not ln.endswith(".0"):
        now = {str(f) for d in SHIPPED for f in pathlib.Path(d).glob("[0-9]*.*") if f.is_file()}
        added = sorted(now - set(filter(None, names)))
        for f in added:
            bad.append(f"{f} is new on {br}, which works toward the patch {ln}: a patch carries no migration, "
                       "so what it needs waits for the next minor's branch")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print(f"  [ok]   every migration shipped in {tag} is unchanged"
              + (f", and none is new on the patch line {ln}" if ln and not ln.endswith(".0") else ""))
    sys.exit(1 if bad else 0)


def unraid():
    """The word Unraid stays where its XML files are the subject:
    the app template and its icon script, the VM XML and
    the module that writes it, the walkthrough of installing from the
    template, and any line that names one of those; everywhere else public
    a feature is said as what it is, never by comparison."""
    allowed = ("platforms/unraid/", "docs/unraid.md", "nodes/unraid-vm.xml", "scripts/dashboard/vmtemplate.py",
               "scripts/startup.d/05-unraid-icon.root.sh", "scripts/lib/lint-checks.py", "docs/design-language.md",
               "docs/sandbox-vm.md")      # the VM XML's walkthrough, host settings and all
    names = ("template", "unraid-vm.xml", "unraid.md", "aerie-workshop.xml", "unraid_", "unraid-", "\"unraid\"", "'unraid'", "net.unraid.", "walkthrough")
    import subprocess
    files = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=False).stdout.split("\n")
    bad = []
    for f in files:
        if not f or f.startswith(allowed) or not f.endswith((".md", ".js", ".py", ".sh", ".html", ".yml", ".yaml", ".txt", ".json", ".toml", ".env", ".example")):
            continue
        try:
            lines = pathlib.Path(f).read_text(encoding="utf-8", errors="replace").splitlines()
        except OSError:
            continue
        for i, ln in enumerate(lines, 1):
            if "unraid" in ln.lower() and not any(n in ln.lower() for n in names):
                bad.append(f"{f}:{i}: {ln.strip()[:100]}")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print("  [ok]   Unraid is named only where its XML files are the subject")
    sys.exit(1 if bad else 0)


def changelog():
    """The changelog names no bug or roadmap number:
    B655 and R209 are the notebook's, which a reader of the public
    repository cannot open; a line points at the commit it landed in, as
    the others do, and at nothing otherwise."""
    import subprocess  # noqa: PLC0415
    bad = []
    lines = pathlib.Path("CHANGELOG.md").read_text(encoding="utf-8", errors="replace").splitlines()
    for i, ln in enumerate(lines, 1):
        if re.search(r"\b[BR]\d{2,}(\.\d+)?\b", ln):
            bad.append(f"CHANGELOG.md:{i}: {ln.strip()[:100]}")
    # ...and every commit the unreleased lines name is one this branch holds:
    # the section is the release's notes, and a hash that is not on the
    # branch (an amended copy, a helper's worktree) links to nothing.
    head = subprocess.run(["git", "rev-list", "HEAD"], capture_output=True, text=True, check=False)
    held = head.stdout.split() if head.returncode == 0 else []
    if held:
        unreleased = True
        for i, ln in enumerate(lines, 1):
            if ln.startswith("## ") and not ln.startswith("## Unreleased"):
                unreleased = False
            if not unreleased:
                continue
            for h in re.findall(r"\b[0-9a-f]{7,12}\b", ln):
                if re.search(r"[a-f]", h) and not any(c.startswith(h) for c in held):
                    bad.append(f"CHANGELOG.md:{i}: names {h}, which is no commit on this branch")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print("  [ok]   the changelog names commits this branch holds, never a bug's or a roadmap item's number")
    sys.exit(1 if bad else 0)


def packs():
    """The official packs under packs/ are the shipped tables in bbtool.json's
    format: tools/packs-export.py --check holds them to it."""
    import subprocess
    r = subprocess.run([sys.executable, "tools/packs-export.py", "--check"], check=False)
    sys.exit(r.returncode)


def dupes():
    """A name defined twice where the second silently wins: a function or
    method twice in one python class or module (the server's Handler
    lost a handler to a later one of the same name), and a top-level name
    declared in two of the page's classic scripts, which share one global
    scope, so the later script fails to load whole."""
    import ast
    bad = []
    for f in sorted(pathlib.Path("scripts").rglob("*.py")):
        try:
            tree = ast.parse(f.read_text(encoding="utf-8"), str(f))
        except (SyntaxError, UnicodeDecodeError, OSError):
            continue
        for scope in [tree, *(n for n in ast.walk(tree) if isinstance(n, ast.ClassDef))]:
            seen = {}
            for n in scope.body:
                if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)) and not n.decorator_list:
                    if n.name in seen:
                        bad.append(f"{f}:{n.lineno}: {n.name} again (first at line {seen[n.name]}), so only this one runs")
                    seen.setdefault(n.name, n.lineno)
    page = pathlib.Path("scripts/dashboard/index.html")
    if page.is_file():
        srcs = re.findall(r'<script src="([\w.-]+\.js)"></script>', page.read_text(encoding="utf-8"))
        owner = {}
        decl = re.compile(r"^(?:let|const|var|function\*?|async function|class)\s+([A-Za-z_$][\w$]*)")
        for src in srcs:
            f = page.parent / src
            if not f.is_file():
                continue
            for i, ln in enumerate(f.read_text(encoding="utf-8").splitlines(), 1):
                m = decl.match(ln)
                if not m:
                    continue
                names = [m.group(1)]
                # let a = 1, b = 2: each name the line declares at its top level
                if ln.startswith(("let ", "var ", "const ")):
                    depth, cur, out = 0, "", []
                    for ch in ln.split(None, 1)[1].rstrip(";"):
                        depth += ch in "([{" or 0
                        depth -= ch in ")]}" or 0
                        if ch == "," and depth == 0:
                            out.append(cur)
                            cur = ""
                        else:
                            cur += ch
                    out.append(cur)
                    names = [mm.group(1) for mm in (re.match(r"\s*([A-Za-z_$][\w$]*)\s*(=|$)", x) for x in out) if mm]
                for nm in names:
                    if nm in owner and owner[nm][0] != src:
                        bad.append(f"scripts/dashboard/{src}:{i}: {nm} is declared in {owner[nm][0]}:{owner[nm][1]} too, so {src} would not load")
                    owner.setdefault(nm, (src, i))
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print("  [ok]   no function, method or page-level name is defined twice")
    sys.exit(1 if bad else 0)


def releasekey():
    """config/aerieos-release.pub parses to the release key, or the key and
    its spare, each 64 hex characters, as its one reader reads it
    (releasepub.py: the Enroll script's and the build's signer's). A file
    that does not parse names no key at all, so every node enrolled from
    that build would pin nothing: a red build here, never that."""
    # The tree being linted, not the copy of aerie this runs from.
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts", "lib"))
    import releasepub                                               # noqa: E402
    keys, why = releasepub.read(os.path.join("config", "aerieos-release.pub"))
    if why:
        print(f"  [FAIL] config/aerieos-release.pub: {why}. It names the release key on one line and its spare on a "
              f"second, each as {releasepub.NAME} and 64 hex characters; as it is, the Enroll script would hand a new "
              "node no key to pin")
        sys.exit(1)
    print("  [ok]   config/aerieos-release.pub names the release key" + (" and its spare" if len(keys) > 1 else "")
          + ", read as the Enroll script and the build's signer read it")
    sys.exit(0)


def releasesigners():
    """config/release-signers' dev lines are config/aerieos-release.pub's keys
    as OpenSSH writes them, each line is a signer in the one namespace it is
    named for, no stable signer is a key the release build holds, and the
    stick maker carries the same lines: tools/release-signers.py --check,
    which --write puts right. A file that drifted is an install that
    refuses every dev build, or a stick checked against other keys."""
    import subprocess
    r = subprocess.run([sys.executable, "tools/release-signers.py", "--check"], check=False)
    sys.exit(r.returncode)


def selectors():
    """A selector no browser reads: :has anywhere inside another :has's
    argument. A browser drops the whole rule for it, every selector in its
    list with it, and says nothing; the read-only Scanners page drew every
    button it meant to hide until a picture showed it."""
    bad = []
    for f in sorted(pathlib.Path("scripts/dashboard").glob("page-*.css")):
        text = f.read_text(encoding="utf-8", errors="replace")
        # Comments out, their newlines kept so a line number stays true.
        text = re.sub(r"/\*.*?\*/", lambda m: "\n" * m.group(0).count("\n"), text, flags=re.S)
        for m in re.finditer(r":has\(", text):
            depth, i = 1, m.end()
            while i < len(text) and depth:
                if text.startswith(":has(", i):
                    line = text.count("\n", 0, m.start()) + 1
                    bad.append(f"{f}:{line}: :has() inside :has(), which drops the whole rule")
                    break
                depth += {"(": 1, ")": -1}.get(text[i], 0)
                i += 1
    for b in dict.fromkeys(bad):
        print(f"  [FAIL] {b}")
    if not bad:
        print("  [ok]   no selector nests :has(), which a browser drops whole")
    return 1 if bad else 0


FORMS_BASELINE = pathlib.Path("scripts/dashboard/test/forms-baseline.json")
_FIELD = re.compile(r"<(input|textarea|select)\b([^>]*)", re.I)
# What is not a form's field: a tick, a choice of one, a file picker behind a
# press, a search over a list, and what is never on show.
_NOT_A_FIELD = re.compile(r'type=\\?["\'](checkbox|radio|hidden|file|search|range|color)', re.I)


def _raw_fields(text):
    """The fields a page file writes itself: every input, textarea and select
    not on a line that hands it to formField, which is where a form's control
    is written."""
    n = 0
    for line in text.splitlines():
        if "formField(" in line:
            continue
        n += sum(1 for m in _FIELD.finditer(line) if not _NOT_A_FIELD.search(m.group(2)))
    return n


def forms():
    """A form is formBox and formField (a form's
    buttons touched its field and hung past it, pointed out many times): the
    part owns the form's layout, so a page cannot write one its own way. The
    fields page code writes outside it are counted per file against
    test/forms-baseline.json, and a count only falls: a new form written by
    hand fails here, and a form moved onto the part lowers its file's number."""
    import json
    base = json.loads(FORMS_BASELINE.read_text(encoding="utf-8")) if FORMS_BASELINE.exists() else {}
    files = sorted([*pathlib.Path("scripts/dashboard").glob("tab-*.js"), *pathlib.Path("scripts/dashboard").glob("nb-*.js"),
                    *pathlib.Path("scripts/dashboard").glob("page-*.js"), pathlib.Path("scripts/dashboard/index.html")])
    bad = []
    for f in files:
        if not f.exists():
            continue
        n, was = _raw_fields(f.read_text(encoding="utf-8", errors="replace")), int(base.get(f.name, 0))
        if n > was:
            bad.append(f"{f}: {n} fields written outside formField, {was} before: a form is formBox and formField (R301)")
        elif n < was:
            bad.append(f"{f}: {n} fields written outside formField, {was} in {FORMS_BASELINE}: lower it to {n}, so it stays down")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print(f"  [ok]   no page writes a form's field outside formField past {FORMS_BASELINE.name}")
    return 1 if bad else 0


# The numbers a doc may say: the samples the notebook's own commands are
# taught with (an item shown, a bug fixed, a step moved from one item to
# another, the first two of each kind), two of which are also the names of
# stores that are not the notebook's at all.
_DOC_SAMPLES = frozenset({"R1", "R2", "R4", "R9", "R12", "B1", "B2", "B7", "B8"})
_DOC_ID = re.compile(r"(?<![A-Za-z0-9_#/-])([BR][0-9]{1,5})(?:\.[0-9]+)?(?![0-9A-Za-z_-])")
_DOC_BINARY = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".svg", ".webp", ".woff2", ".zip", ".gz", ".pdf", ".mp4", ".webm")


def doc_ids_in(line):
    """The numbers of the notebook's a line of a doc says, the commands'
    samples aside."""
    return [m.group(0) for m in _DOC_ID.finditer(line) if m.group(1) not in _DOC_SAMPLES]


def docids():
    """No doc names an item of the notebook: a roadmap item's or a bug's
    number is the space's own, which a reader of the repository cannot
    open, so a doc says what was decided and leaves the number out. Every
    tracked Markdown file and every text file under docs/ is read, the
    changelog aside, which its own check holds; none is allowed, and
    nothing is counted against a baseline."""
    import subprocess
    listed = subprocess.run(["git", "ls-files", "*.md", "docs"], capture_output=True, text=True, check=False).stdout.split("\n")
    bad = []
    for f in sorted(set(listed)):
        if not f or f == "CHANGELOG.md" or f.lower().endswith(_DOC_BINARY):
            continue
        try:
            text = pathlib.Path(f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(text.split("\n"), 1):
            for word in doc_ids_in(line):
                bad.append(f"{f}:{n}: {word} is a number of the notebook's, which a reader of the repository cannot open: "
                           "say what it decided in words and leave the number out")
    for b in bad[:40]:
        print(f"  [FAIL] {b}")
    if len(bad) > 40:
        print(f"  [FAIL] ...and {len(bad) - 40} more")
    if not bad:
        print("  [ok]   no doc names a roadmap item or a bug by its number")
    return 1 if bad else 0


CITES_BASELINE = pathlib.Path("tools/cites-baseline.json")
# A tracker's number as it is written (R12, B340), and a dated word of the
# operator's. A linter's rule code after noqa is neither.
_CITE_ID = re.compile(r"(?<![A-Za-z0-9_#/.-])[BR][0-9]{1,4}(?![0-9A-Za-z_-])")
_CITE_DATED = re.compile(r"[Oo]perator[^)\n]{0,40}?\b[0-9]{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)")
_CITE_NOT = re.compile(r"(?:noqa|nosemgrep)[:=]?[ \t]*[A-Za-z0-9_.,\[\] =-]*")
_CITE_ROOTS = ("scripts", "tools", "nodes", "image", "lab", "platforms", "apps")
_CITE_SKIP = (".png", ".jpg", ".ico", ".svg", ".woff2", ".zip", ".gz", ".json", ".lock", ".jar", ".keystore", ".pdf", ".md", ".txt", ".xml")


def _cites_in(text):
    text = _CITE_NOT.sub("", text)
    return len(_CITE_ID.findall(text)) + len(_CITE_DATED.findall(text))


def cites():
    """A comment says what the code does and why. Who asked for it and on
    which day is the commit's to say, and a roadmap item's or a bug's number
    is the notebook's, which a reader of the repository cannot open. Each
    tracked source file's count of such numbers and dated citations is held
    to tools/cites-baseline.json, where a file not named has none, and a
    count only falls: what is left there is a number that is the code's own
    subject (the ids' own module, a test's sample item). A migration that
    shipped is never edited, so those are not counted."""
    import json
    import subprocess
    base = json.loads(CITES_BASELINE.read_text(encoding="utf-8")) if CITES_BASELINE.exists() else {}
    listed = subprocess.run(["git", "ls-files", *_CITE_ROOTS], capture_output=True, text=True, check=False).stdout.split("\n")
    bad, seen = [], set()
    for f in listed:
        if not f or f.endswith(_CITE_SKIP) or "/statemigrations/" in f:
            continue
        try:
            n = _cites_in(pathlib.Path(f).read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            continue
        seen.add(f)
        was = int(base.get(f, 0))
        if n > was:
            bad.append(f"{f}: {n} tracker numbers or dated citations, {was} allowed: say what the code does and why, "
                       "and leave who asked and when to the commit")
        elif n < was:
            bad.append(f"{f}: {n} tracker numbers or dated citations, {was} in {CITES_BASELINE}: lower it to {n}, so it stays down")
    for f in sorted(set(base) - seen):
        bad.append(f"{f} is in {CITES_BASELINE} and is no tracked source file: take its line out")
    for b in bad[:40]:
        print(f"  [FAIL] {b}")
    if len(bad) > 40:
        print(f"  [FAIL] ...and {len(bad) - 40} more")
    if not bad:
        print(f"  [ok]   no source file cites a tracker number or a dated instruction past {CITES_BASELINE.name} ({sum(base.values())} left in {len(base)} files)")
    return 1 if bad else 0


# The product's name is said once, in scripts/lib/names, and read from there
# (lib/product.py, lib/common.sh). The name it had before is still spelled
# across the tree: in what is printed, in variables, in paths on a disk.
# Each tracked file's count of it, in any case, is held to
# tools/oldname-baseline.json, where a file not named has none, and a count
# only falls: what is left is taken out a kind at a time, each with what an
# install needs to follow it. A migration that shipped is never edited and
# is not counted; nor are the fixtures a release kept, nor the table itself,
# which is where an earlier name is kept so that it is still answered to.
OLDNAME_BASELINE = pathlib.Path("tools/oldname-baseline.json")
OLDNAME_TABLE = "scripts/lib/names"
# ...nor the table's words where a file that cannot read it carries them, in
# the block tools/names-carry.py writes.
_OLDNAME_CARRIED = re.compile(r"(?ms)^# >>> the product's words.*?^# <<< the end of the product's words$")
_OLDNAME = re.compile("b" + "uilderbot", re.I)
_OLDNAME_SKIP = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff2", ".zip", ".gz", ".xz", ".jar", ".keystore", ".pdf", ".apk",
                 ".bin", ".bundle", ".bbbackup")
_OLDNAME_KEPT = ("/statemigrations/", "/unit/packformat/", "/unit/keptbundles/", "/test/upgrade/", "CHANGELOG.md")


def oldname_counts():
    """{file: how many times it says the name the product had before}."""
    import subprocess
    out = {}
    for f in subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=False).stdout.split("\n"):
        if not f or f.lower().endswith(_OLDNAME_SKIP) or any(k in "/" + f for k in _OLDNAME_KEPT) or f in (str(OLDNAME_BASELINE), OLDNAME_TABLE):
            continue
        try:
            n = len(_OLDNAME.findall(_OLDNAME_CARRIED.sub("", pathlib.Path(f).read_text(encoding="utf-8"))))
        except (OSError, UnicodeDecodeError):
            continue
        if n:
            out[f] = n
    return out


def oldname():
    """The name the product had before is spelled in no new place, and in
    fewer of the old ones each time: every file's count is held to
    tools/oldname-baseline.json, and only falls (`--write` after a count
    fell rewrites the baseline to what the tree holds)."""
    import json
    now = oldname_counts()
    if args and args[0] == "--write":
        OLDNAME_BASELINE.write_text(json.dumps(dict(sorted(now.items())), indent=1) + "\n", encoding="utf-8")
        print(f"  [ok]   {OLDNAME_BASELINE}: {sum(now.values())} left in {len(now)} files")
        return 0
    base = json.loads(OLDNAME_BASELINE.read_text(encoding="utf-8")) if OLDNAME_BASELINE.exists() else {}
    bad = []
    for f, n in sorted(now.items()):
        was = int(base.get(f, 0))
        if n > was:
            bad.append(f"{f}: says the product's earlier name {n} times, {was} allowed: read the name from scripts/lib/names "
                       "(lib/product.py, lib/common.sh), and give what freezes a name that says nothing of the product")
    lower = [f for f in base if int(base[f]) > now.get(f, 0)]
    if lower and not bad:
        bad.append(f"{len(lower)} file(s) say it less than {OLDNAME_BASELINE} allows ({', '.join(sorted(lower)[:4])}{'...' if len(lower) > 4 else ''}): "
                   f"python3 scripts/lib/lint-checks.py oldname --write keeps the count down")
    for b in bad[:40]:
        print(f"  [FAIL] {b}")
    if len(bad) > 40:
        print(f"  [FAIL] ...and {len(bad) - 40} more")
    if not bad:
        print(f"  [ok]   the product's earlier name is in no new place: {sum(now.values())} left in {len(now)} files, and the count only falls")
    return 1 if bad else 0


# Git run in a folder obeys that folder's own .git: its config names
# programs (a filesystem monitor for every status, drivers, a credential
# helper), its hooks are scripts. A space's tree is a session's to write, so
# the dashboard's python reads and writes one through git.py's own git dir
# (git.read, git.read_run, git.run, git.config_get) and never with `git -C`.
# What still does is counted per file in tools/treegit-baseline.json, where a
# file not named has none, and a count only falls.
TREEGIT_BASELINE = pathlib.Path("tools/treegit-baseline.json")
_TREEGIT = re.compile(r'''\[\s*["']git["']\s*,\s*["']-C["']''')


def treegit():
    """Each dashboard module's count of `git -C` runs, held to
    tools/treegit-baseline.json: a new one is refused with what to call
    instead, and one taken out lowers the file's line so it stays down."""
    import json
    import subprocess
    base = json.loads(TREEGIT_BASELINE.read_text(encoding="utf-8")) if TREEGIT_BASELINE.exists() else {}
    listed = subprocess.run(["git", "ls-files", "scripts/dashboard/*.py"], capture_output=True, text=True, check=False).stdout.split("\n")
    bad, seen = [], set()
    for f in listed:
        if not f or "/unit/" in f or "/roottier/" in f or "/statemigrations/" in f:
            continue
        try:
            n = len(_TREEGIT.findall(pathlib.Path(f).read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
        seen.add(f)
        was = int(base.get(f, 0))
        if n > was:
            bad.append(f"{f}: {n} runs of git -C, {was} allowed: git run in a tree obeys the tree's own config and hooks, "
                       "so read with git.read or git.read_run, write with git.run, and read its config with git.config_get")
        elif n < was:
            bad.append(f"{f}: {n} runs of git -C, {was} in {TREEGIT_BASELINE}: lower it to {n}, so it stays down")
    for f in sorted(set(base) - seen):
        bad.append(f"{f} is in {TREEGIT_BASELINE} and is no dashboard module: take its line out")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print(f"  [ok]   no dashboard module runs git -C past {TREEGIT_BASELINE.name} ({sum(base.values())} left in {len(base)} files)")
    return 1 if bad else 0


# What an entry of the catalog is and does is its manifest's to say: a
# coding agent's quirk, a toolchain's own step, is a field there, never a
# branch or a map in the page's, the server's or the node agent's code that
# names it. So an entry's own name written in code as a word in quotes only
# ever gets rarer: counted per file in tools/entrynames-baseline.json, where
# a file not named has none. The names are read from what this tree ships
# (the official packs' names, the toolchains' table) and from the coding
# agents' packs its tests are handed (test/agent-packs: no agent comes with
# AerieOS, and the catalog's are the same agents), each agent's command
# too, never listed here; the ones that are also ordinary words of this
# code (a node is a machine here) are left out, since a count of them would
# say nothing.
ENTRYNAMES_BASELINE = pathlib.Path("tools/entrynames-baseline.json")
_ENTRYNAMES_ORDINARY = frozenset(("node", "go", "python", "rust", "audio", "graphics", "diagrams", "documents", "office", "ftp", "open"))
_ENTRYNAMES_SKIP = ("/unit/", "/test/", "/statemigrations/", "/roottier/", "/static/")
_ENTRYNAMES_CODE = (".py", ".js", ".sh", "")


def entry_names():
    """The names an entry of this tree goes by: each official pack's name,
    each coding agent's of the tests' packs and its command, and each
    toolchain's name, but for the ordinary words."""
    import json
    names = set()
    for p in sorted([*pathlib.Path("packs").glob("*/*/bbtool.json"), *pathlib.Path("test/agent-packs").glob("*/bbtool.json")]):
        if p.parts[:2] == ("packs", "services"):
            continue
        try:
            m = json.loads(p.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        names.add(str(m.get("name") or ""))
        a = m.get("agent") if isinstance(m.get("agent"), dict) else {}
        names.add(str(a.get("command") or ""))
    try:
        names.update(str(r.get("name") or "") for r in json.loads(pathlib.Path("config/toolchains.json").read_text(encoding="utf-8"))["toolchains"])
    except (OSError, ValueError, KeyError, TypeError):
        pass
    return {n for n in names if len(n) >= 3 and n not in _ENTRYNAMES_ORDINARY}


def entrynames():
    """Each code file's count of an entry's own name as a quoted word, held
    to tools/entrynames-baseline.json: a new one is refused with where it
    belongs, and one taken out lowers the file's line so it stays down."""
    import json
    import subprocess
    names = entry_names()
    if not names:
        print("  [ok]   this tree ships no entry to name")
        return 0
    quoted = re.compile(r"""(["'])(%s)\1""" % "|".join(sorted(map(re.escape, names), key=len, reverse=True)))
    base = json.loads(ENTRYNAMES_BASELINE.read_text(encoding="utf-8")) if ENTRYNAMES_BASELINE.exists() else {}
    listed = subprocess.run(["git", "ls-files", "scripts", "nodes"], capture_output=True, text=True, check=False).stdout.split("\n")
    bad, seen = [], set()
    for f in listed:
        if not f or any(x in f for x in _ENTRYNAMES_SKIP) or pathlib.PurePath(f).suffix not in _ENTRYNAMES_CODE:
            continue
        try:
            n = len(quoted.findall(pathlib.Path(f).read_text(encoding="utf-8")))
        except (OSError, UnicodeDecodeError):
            continue
        if n:
            seen.add(f)
        was = int(base.get(f, 0))
        if n > was:
            bad.append(f"{f}: {n} of an entry's own name in quotes, {was} allowed: what one agent or toolchain needs is a field of its "
                       "manifest that the code reads for every entry, never a branch or a map that names it")
        elif n < was:
            bad.append(f"{f}: {n} of an entry's own name in quotes, {was} in {ENTRYNAMES_BASELINE}: lower it to {n}, so it stays down"
                       if n else f"{f}: none of an entry's own name left, {was} in {ENTRYNAMES_BASELINE}: take its line out")
    for f in sorted(set(base) - seen):
        if not pathlib.Path(f).exists():
            bad.append(f"{f} is in {ENTRYNAMES_BASELINE} and is no code file of this tree: take its line out")
    for b in bad:
        print(f"  [FAIL] {b}")
    if not bad:
        print(f"  [ok]   no code names an entry past {ENTRYNAMES_BASELINE.name} ({sum(base.values())} left in {len(base)} files)")
    return 1 if bad else 0


# Every coding agent is a pack, installed, signed in, launched and read by
# one path, whoever packed it. What used to tell the agents a release
# carried from the ones a pack brought (a table of their own, jobs of their
# own, a second list on a node, a branch on a row's `pack`) is gone, and
# stays gone: each of these is a name or a shape of that second path, and
# none of them is written in code again. A new way of telling two agents
# apart belongs in the manifest every agent's row is made from.
_AGENTPATH_GONE = (
    (r"agent-table\.json|agent-recipes\.json|agent-legacy\.json", "a table of some agents' own: an agent's facts are its pack's manifest"),
    (r"\bagentcode\b|\bclaudecode\b|\bcatalogagents\b", "a module for the agents a release carries alone: nodeagents.py and the toolchains answer for every agent"),
    (r"\bAGENT_INSTALLS\b|\bCLAUDE_INSTALL\b|\bAGENT_LOGINS\b|\bAGENT_LOGOUTS\b|\bSHIPPED_AGENTS\b|\bAGENT_SHIPPED\b",
     "a list of the agents a release carries: the node reads every agent from the bundle's rows"),
    (r"\bpack_adapter\b|\bshipped_adapter\b|\bpack_rows\b|\bpack_signins\b|\bpack_agent_ids\b|\$PACK_AGENT\b|\bPACK_AGENT=",
     "a second reading for a pack's agent: every agent is a row of the one list (lib/agentids.py)"),
    (r"\.update_job\b|\.login_job\b|\.logout_job\b|\binstallable\(\)|\bby_tool\(",
     "a job of one agent's own: an agent is installed by its pack's toolchain job and signed in by the one pair of jobs"),
    (r"\b(?:a|ag|agent|got)\.pack\b|kind === \"agent\" && !r\.pack|\bpack: !!r\.pack\b",
     "a branch on whether an agent came as a pack: every agent did"),
    (r"\bclaude_missing\b|\bclaude_code\b|AERIE_[A-Z]+_INSTALLER\b|AERIE_[A-Z]+_LATEST_URL\b|\bAERIE_TOOLPACKS_JSON\b",
     "a word of the install path only some agents had"),
)
_AGENTPATH_SKIP = ("/unit/", "/test/", "/statemigrations/", "/roottier/", "/static/", "scripts/lib/lint-checks.py")
_AGENTPATH_CODE = (".py", ".js", ".sh", ".kt", "")


def agentpath():
    """No code file names what told a release's own coding agents from a
    pack's: the names and shapes of that second path (_AGENTPATH_GONE), in
    the scripts, the node's programs, the tools and the phone app."""
    import subprocess
    listed = subprocess.run(["git", "ls-files", "scripts", "nodes", "tools", "apps/android/app/src/main"], capture_output=True, text=True, check=False).stdout.split("\n")
    gone = [(re.compile(pat), why) for pat, why in _AGENTPATH_GONE]
    bad = []
    for f in listed:
        if not f or any(x in f for x in _AGENTPATH_SKIP) or pathlib.PurePath(f).suffix not in _AGENTPATH_CODE:
            continue
        try:
            lines = pathlib.Path(f).read_text(encoding="utf-8").split("\n")
        except (OSError, UnicodeDecodeError):
            continue
        for i, line in enumerate(lines, 1):
            for pat, why in gone:
                m = pat.search(line)
                if m:
                    bad.append(f"{f}:{i}: {m.group(0)} is {why}")
    for b in bad[:40]:
        print(f"  [FAIL] {b}")
    if len(bad) > 40:
        print(f"  [FAIL] ...and {len(bad) - 40} more")
    if not bad:
        print("  [ok]   every coding agent goes one way: nothing names a second path for some of them")
    return 1 if bad else 0


# Names this repository does not say: other projects of its maker's, which a
# reader of it cannot follow and which are not its to name. Held as hashes
# (sha256 of the name in lowercase letters and digits run together, its first
# sixteen hex digits) so that this check does not say them either; the plain
# list is in the project's notebook. One set is matched however the name's
# words are joined but by a space (Name, name, a-name, a.name, a_name), the
# other across a space too, for a name ordinary words would not make.
# An address of one of the maker's own machines is held the same way, its
# numbers run together: a fixture takes one nobody has (1.2.3.4 for a
# public one, since the code that asks whether an address is routable says
# no to the documentation ranges).
_UNSAID_TIGHT = frozenset((
    "0930417631d146a6", "125da644b1bbd22d", "18b5c3511317576d", "1c7454ae163a3a77", "380748f177701518",
    "3e47c7d0dbe5ad25", "4928887f49fc902d", "4f184979435e7245", "59b888d269ed5825", "6e87fdb2c1f245a2",
    "7d6a3ef9b5108a68", "939eaa0641e023c5", "93c77ec53bc59c05", "944691f4069f15df", "9764201c873bf971",
    "af07d431bed9b179", "bde60fd39bf34633", "d3014d162f7cad1e", "ec17d0de05966bdc", "fbc4b01f101953ce",
))
_UNSAID_LOOSE = frozenset((
    "2a4061834f079991", "54e6c93c5cdce0ba", "59b888d269ed5825", "6e87fdb2c1f245a2", "944691f4069f15df",
    "f29540481bc5888e", "fdae6654b87780f1",
))
_UNSAID_LENGTHS = frozenset((7, 8, 9, 10, 11, 12, 15, 16, 17, 18))
_UNSAID_PART = re.compile(r"[A-Z]+(?![a-z])|[A-Z]?[a-z]+|[0-9]+")
_UNSAID_SKIP = (".png", ".jpg", ".jpeg", ".gif", ".ico", ".woff2", ".zip", ".gz", ".xz", ".jar", ".keystore", ".pdf", ".apk", ".bin")


def said_hash(name):
    """A name as the two sets hold it."""
    import hashlib
    return hashlib.sha256("".join(_UNSAID_PART.findall(name)).lower().encode("utf-8")).hexdigest()[:16]


def unsaid_in(line, tight=_UNSAID_TIGHT, loose=_UNSAID_LOOSE, lengths=_UNSAID_LENGTHS):
    """The stretches of a line that say a held name, as the line has them:
    its words taken apart at capitals, digits and anything that is neither,
    then one to five in a row tried together."""
    import hashlib
    parts = [(m.group(0).lower(), m.start(), m.end()) for m in _UNSAID_PART.finditer(line)]
    found = []
    for i in range(len(parts)):
        joined, close = "", True
        for j in range(i, min(i + 5, len(parts))):
            if j > i:
                gap = line[parts[j - 1][2]:parts[j][1]]
                if len(gap) > 1 or (gap and gap not in " -_./"):
                    break
                close = close and gap != " "
            joined += parts[j][0]
            if len(joined) in lengths:
                digest = hashlib.sha256(joined.encode("utf-8")).hexdigest()[:16]
                if digest in loose or (close and digest in tight):
                    found.append(line[parts[i][1]:parts[j][2]])
    return found


def unsaid():
    """No tracked file names another project of the maker's or an address
    of a machine of theirs: where a bug was met is said in words, and a
    sample takes a made-up name."""
    import subprocess
    listed = subprocess.run(["git", "ls-files"], capture_output=True, text=True, check=False).stdout.split("\n")
    bad = []
    for f in listed:
        if not f or f.lower().endswith(_UNSAID_SKIP):
            continue
        try:
            if os.path.getsize(f) > 4_000_000:
                continue
            text = pathlib.Path(f).read_text(encoding="utf-8")
        except (OSError, UnicodeDecodeError):
            continue
        for n, line in enumerate(text.split("\n"), 1):
            for words in unsaid_in(line):
                if words.replace(".", "").isdigit():
                    bad.append(f"{f}:{n}: '{words}' is an address this repository does not say: a fixture takes a made-up one")
                    continue
                bad.append(f"{f}:{n}: '{words}' is a name this repository does not say: say what happened in words, or give a sample a made-up name")
    for b in bad[:40]:
        print(f"  [FAIL] {b}")
    if len(bad) > 40:
        print(f"  [FAIL] ...and {len(bad) - 40} more")
    if not bad:
        print("  [ok]   no file names another project of the maker's")
    return 1 if bad else 0


def held():
    """docs/compatibility.md lists what stays the same from release to
    release, each surface with who depends on it, how it is versioned and
    the test that holds it. Every surface on the page says all three, and
    every file its Held by names is in the tree: a surface whose test was
    deleted or renamed fails here, where it is seen, and not at the release
    that broke somebody."""
    page = os.path.join("docs", "compatibility.md")
    try:
        with open(page, encoding="utf-8") as f:
            text = f.read()
    except OSError:
        print(f"  [FAIL] {page} is not there: it is the list of what a release may not change")
        return 1
    bad, surfaces, files = [], 0, 0
    for part in re.split(r"(?m)^### ", text)[1:]:
        name, _, body = part.partition("\n")
        body = re.split(r"(?m)^## ", body)[0]
        surfaces += 1
        said = {m.group(1): m.group(2) for m in re.finditer(r"(?ms)^- \*\*(Who depends on it|Versioned by|Held by)\*\*:(.*?)(?=^- \*\*|\Z)", body)}
        for want in ("Who depends on it", "Versioned by", "Held by"):
            if not (said.get(want) or "").strip():
                bad.append(f"{name.strip()}: says no {want}")
        named = [t for t in re.findall(r"`([^`\s]+)`", said.get("Held by") or "") if "/" in t]
        if "Held by" in said and not named:
            bad.append(f"{name.strip()}: its Held by names no file of the tree")
        for rel in named:
            files += 1
            if not os.path.isfile(rel):
                bad.append(f"{name.strip()}: {rel} is not in the tree, so nothing holds it")
    if not surfaces:
        bad.append("the page lists no surface (a ### heading each)")
    for ln in bad:
        print(f"  [FAIL] {page}: {ln}")
    if not bad:
        print(f"  [ok]   {page}: {surfaces} surfaces, each with who depends on it, how it is versioned and a test that is in the tree ({files} files named)")
    return 1 if bad else 0


# The contracts a released client reads the controller by: each names every
# call its client makes and the fields it reads from each answer.
CONTRACTS = ("apps/android/api-surface.json", "scripts/dashboard/test/device-api.json", "scripts/dashboard/test/session-api.json")
# A contract's words about itself, which may be reworded freely.
CONTRACT_PROSE = {"_", "handshake", "source", "suite", "contract", "says", "needs", "by", "ask", "dropped"}


def _contract_rows(lst):
    """A contract's list of calls by what names each (its method, its path
    and the action it sends or the query it asks with), or None for a list
    that is not one."""
    if not (lst and all(isinstance(x, dict) and "path" in x for x in lst)):
        return None
    out = {}
    for x in lst:
        sends = x.get("sends") if isinstance(x.get("sends"), dict) else {}
        ask = x.get("ask") if isinstance(x.get("ask"), str) else ""
        name = " ".join(filter(None, (str(x.get("method") or ""), x["path"], str(sends.get("action") or sends.get("kind") or ask or ""))))
        out[name if name not in out else f"{name} ({len(out)})"] = x
    return out


def contract_gone(then, now, at=""):
    """What `then`, a contract as a release carried it, names that `now`
    no longer does: a call, a field, an action, a field's type that is no
    longer one of those it was, a number that went back. A client of that
    release reads every one of them."""
    out = []
    if isinstance(then, dict):
        if not isinstance(now, dict):
            return [f"{at or 'the file'} is no longer a record"]
        for k, v in then.items():
            if k in CONTRACT_PROSE:
                continue
            here = f"{at}.{k}" if at else k
            out += contract_gone(v, now[k], here) if k in now else [f"{here} is gone"]
    elif isinstance(then, list):
        if not isinstance(now, list):
            return [f"{at} is no longer a list"]
        a, b = _contract_rows(then), _contract_rows(now) or {}
        if a is not None:
            for k, v in a.items():
                out += contract_gone(v, b[k], f"{at}: {k}") if k in b else [f"{at}: {k} is gone"]
        elif all(isinstance(x, str) for x in then):
            if at.endswith("[]"):       # a row's columns, by position
                out += [f"{at} changed its columns"] if now[:len(then)] != then else []
            else:
                out += [f"{at}: {x} is gone" for x in then if x not in now]
    elif isinstance(then, str):
        if not isinstance(now, str) or (then != "any" and not set(now.split("|")) <= set(then.split("|"))):
            out.append(f"{at} was {then} and is {now}")
    elif isinstance(then, (int, float)) and not isinstance(then, bool):
        if not isinstance(now, (int, float)) or isinstance(now, bool) or now < then:
            out.append(f"{at} went back from {then}")
    return out


def contracts():
    """The apps' and the session command's contracts against the copies the
    newest release carried, additions only: a client of that release is in
    somebody's hands and reads every call and field its contract named, so
    none of them is taken out or retyped here. What that client had already
    stopped reading is taken out by naming it in the contract's `dropped`
    list, word for word as this check says it, and a name there that the
    release's copy does not hold fails too, so the list empties itself."""
    import subprocess

    def git(*a):
        return subprocess.run(["git", *a], capture_output=True, check=False)
    # The release before this commit's own: a tag's build runs this check on
    # the tagged commit, where the newest tag is the commit itself, and held
    # to itself a contract has dropped nothing, so every line of a dropped
    # list read as stale and the tag's build failed.
    here = set(git("tag", "--points-at", "HEAD").stdout.decode().split())
    tag = newest_release([t for t in git("tag", "-l", "v[0-9]*").stdout.decode().split() if t not in here])
    if not tag:
        print("  [ok]   no release tag yet, so no client is held to a contract")
        return 0
    bad, held = [], 0
    for path in CONTRACTS:
        try:
            now = json.loads(pathlib.Path(path).read_text(encoding="utf-8"))
        except OSError:
            if git("cat-file", "-e", f"{tag}:{path}").returncode == 0:
                bad.append(f"{path} is gone: {tag} carried it and its clients read by it")
            continue
        except ValueError:
            bad.append(f"{path} is not JSON")
            continue
        was = git("show", f"{tag}:{path}")
        if was.returncode != 0:
            continue                    # new since the release: nothing to hold it to yet
        try:
            then = json.loads(was.stdout.decode("utf-8"))
        except ValueError:
            continue
        held += 1
        gone = contract_gone(then, now)
        dropped = [str(d) for d in (now.get("dropped") or [])] if isinstance(now, dict) else []
        bad += [f"{path}: {g} since {tag}, whose clients read it: put it back, or name it in the contract's dropped list "
                "if that release's client had stopped reading it" for g in gone if g not in dropped]
        bad += [f"{path}: its dropped list names \"{d}\", which is nothing {tag} carried: take the line out" for d in dropped if d not in gone]
    for ln in bad:
        print(f"  [FAIL] {ln}")
    if not bad:
        print(f"  [ok]   {held} contract(s) hold everything {tag}'s copies named: additions only")
    return 1 if bad else 0


CHECKS = {"oldname": oldname, "contracts": contracts, "held": held, "runner": runner, "selectors": selectors, "forms": forms, "cites": cites, "docids": docids, "treegit": treegit, "entrynames": entrynames, "agentpath": agentpath, "unsaid": unsaid, "xml": xml_, "settings": settings, "layout": layout, "hosted": hosted, "pinned": pinned,
          "channels": channels, "shipped": shipped, "formats": formats, "packs": packs, "unraid": unraid,
          "changelog": changelog, "dupes": dupes, "releasekey": releasekey, "releasesigners": releasesigners}

def to_top():
    """Run from the repository's top, wherever inside it the check was
    started: every check names its files from there, and started from a
    folder below it each glob matched nothing and the check passed without
    reading a file. A path among the arguments is kept as the one it named.
    Outside a repository nothing moves."""
    import subprocess
    try:
        top = subprocess.run(["git", "rev-parse", "--show-toplevel"], capture_output=True, text=True,
                             timeout=30, check=False).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return
    if not top or os.path.realpath(top) == os.path.realpath(os.getcwd()):
        return
    args[:] = [os.path.abspath(a) if os.path.exists(a) else a for a in args]
    os.chdir(top)


if __name__ == "__main__":
    to_top()
    # What a check returns is its verdict: layout answered 1 for a tracked
    # file its page does not name and this line dropped it, so the check
    # printed FAIL and lint was clean (the audit of 13 Nov).
    sys.exit(CHECKS[verb]() or 0)
