#!/usr/bin/env python3
"""Rename the product across a checkout, from the names table.

    tools/product-rename.py [--name NAME] [--short WORD] [--edition "NAME"] [--command WORD] [--slug WORD] [--prefix WORD] [--apply] [ROOT]

What runs reads the table (scripts/lib/names) at the moment it says a name,
so a rename is first an edit to it: each name given here takes its line,
and the one it replaces goes first on that kind's earlier list, which is
what keeps an install, a script or a session that still says it answered.
The rest of the tree spells today's names where a file cannot read the
table (a document, a test's expectation, a file or a package named for
the product): this rewrites those, file names included, and then the
blocks tools/names-carry.py writes.

Dry by default: what would change, by kind of name and kind of file. With
--apply ROOT is rewritten, so give it a copy (a worktree or an archive's
folder), never a tree with work in it.

Left as they are, since nothing in the tree can move them:
  the addresses (the domain, the repositories, the image), which a rename
    reaches through their own hosts first (docs/compatibility.md);
  the app's id in its store, a new app if it changed;
  ORIGIN, the word what was made under the first name is labeled with;
  the catalog's tier for the packs the maintainers wrote (aerie), a word an
    index stores and every release reads;
  what a disk already laid is read by: the words on the kernel's line and a
    parity disk's partition label;
  the folder a space's repository carries (.aerie), which installs read;
  history: the changelog, shipped migrations, the upgrade suite's
    snapshots, a pack format's kept manifests, the design decisions.
"""
import argparse
import collections
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.append(os.path.join(HERE, "..", "scripts", "lib"))
import product  # noqa: E402

TABLE = "scripts/lib/names"
NEVER = ("CHANGELOG.md", TABLE, "scripts/dashboard/statemigrations/", "scripts/dashboard/migrations/",
         "scripts/dashboard/test/upgrade/", "scripts/dashboard/unit/packformat/", "docs/decisions.md",
         "tools/oldname-baseline.json", "tools/product-rename.py")
KIND = (("docs", ("docs/", "README", "CONTRIBUTING", "CLAUDE")), ("tests", ("scripts/dashboard/test/", "scripts/dashboard/unit/", "lab/")),
        ("page", ("scripts/dashboard/tab-", "scripts/dashboard/nb-", "scripts/dashboard/page-", "scripts/dashboard/index")),
        ("server", ("scripts/dashboard/",)), ("agent", ("scripts/agent/",)), ("briefing", ("config/templates/",)),
        ("apps", ("apps/",)), ("os", ("image/", "nodes/")), ("scripts", ("scripts/",)), ("tools", ("tools/",)), ("ci", (".github/",)))
# Each name's earlier list in the table.
EARLIER = {"NAME": "EARLIER_NAMES", "COMMAND": "EARLIER_COMMANDS", "SAY": "EARLIER_SAYS", "PREFIX": "EARLIER_PREFIXES",
           "SLUG": "EARLIER_SLUGS"}


def kind(f):
    return next((k for k, pre in KIND for p in pre if f.startswith(p)), "other")


def kept(t):
    """What a rename never rewrites, as patterns: the addresses and the app's
    id, which carry today's slug but are other hosts' names."""
    words = [t.get("DOMAIN", ""), t.get("REPOSITORY", ""), t.get("IMAGE", "")]
    # As written, or with its dots and slashes escaped in a pattern.
    pats = ["".join(r"\\?" + re.escape(c) if c in "./" else re.escape(c) for c in w) + r"[\w.-]*" for w in words if w]
    slug = t["SLUG"]
    # The repositories beside this one, and the app's id and its folders.
    if t.get("REPOSITORY"):
        pats.append(re.escape(t["REPOSITORY"].split("/")[0]) + r"/" + re.escape(slug) + r"[\w.-]*")
    pats += [rf"org\.{re.escape(slug)}\.app\w*", rf"org/{re.escape(slug)}/app\b"]
    # A parity disk's partition label, read back off disks already laid
    # (docs/compatibility.md, the installed system's disk).
    pats.append(rf"\b{re.escape(t['COMMAND'])}-p(?=\d|\{{)")
    # The catalog's tier for the maintainers' own packs, a stored word that is
    # the first short name's and stays it (docs/compatibility.md, short tags):
    # as an entry's tier, in a list of the tiers and as a key of their words.
    # The word stands quoted right after "tier" ("tier": "aerie", --tier
    # "aerie", the tier `aerie`); "the unit tier (aerie tests unit)" is the
    # command and is renamed.
    pats += [r"\btier\W{1,4}aerie(?=\\?[\"'`])", r"[\"']aerie[\"'](?=,\s*[\"'](?:verified|vetted)[\"'])",
             r"[\"']official[\"'],\s*[\"']aerie[\"']", r"[\"']aerie[\"'](?=:\s*[\"']Packaged by)"]
    # The catalog's folder for those packs, a path its signed index stores.
    pats.append(r"\bpacks/aerie/")
    # The image's own words on the kernel's line, refused by a glob of their
    # head in the slot tool's case: the words stay, so the glob does too.
    pats.append(rf"\b{re.escape(t['COMMAND'])}\*(?=\|)")
    # An address is one whatever its case (a registry reads it in lower case).
    return re.compile("|".join(f"(?:{p})" for p in pats), re.I)


# Where a name starts: after anything but a letter or a digit, or right
# after an escape in a string (a name at the head of "\nNAME=1").
AT = r"(?:(?<![A-Za-z0-9_])|(?<=\\[ntr0]))"


def rules(t, new):
    """[(kind, pattern, replacement)] for each name that changes."""
    out = []
    # The edition before the command, whose word its host name starts with:
    # as it is read, as a container and a folder are named, as a host is.
    ed, new_ed = t.get("EDITION", ""), new.get("EDITION")
    if new_ed and ed and new_ed != ed:
        for was, now in ((ed, new_ed), (ed.replace(" ", "-"), new_ed.replace(" ", "-")),
                         (ed.replace(" ", "-").lower(), new_ed.replace(" ", "-").lower())):
            out.append(("edition", re.compile(rf"(?<![\w-]){re.escape(was)}(?![\w-])"), now))
    if new.get("SHORT") and t.get("SHORT") and new["SHORT"] != t["SHORT"]:
        out.append(("short", re.compile(rf"\b{re.escape(t['SHORT'])}\b"), new["SHORT"]))
    if new.get("NAME") and new["NAME"] != t["NAME"]:
        out.append(("name", re.compile(rf"(?:\b|(?<=\\[ntr0])){re.escape(t['NAME'])}\b"), new["NAME"]))
    if new.get("SLUG") and new["SLUG"] != t["SLUG"]:
        out.append(("slug", re.compile(rf"(?:(?<![A-Za-z0-9])|(?<=\\[ntr0])){re.escape(t['SLUG'])}(?![A-Za-z0-9])"), new["SLUG"]))
        # In capitals, as a file a space is given is named (SLUG-BRIEF.md);
        # never before an underscore, where it is an earlier variable's prefix.
        out.append(("slug", re.compile(rf"(?<![A-Za-z0-9_]){re.escape(t['SLUG'].upper())}(?![A-Za-z0-9_])"), new["SLUG"].upper()))
    if new.get("NAME") and new["NAME"] != t["NAME"]:
        # A link to a heading that says the name's possessive (#what-stays-aerieoss-own),
        # which the rule for the name, in its case, does not reach.
        out.append(("name", re.compile(rf"(?<=[#-]){re.escape(t['NAME'].lower())}(?=s-)"), new["NAME"].lower()))
    if new.get("PREFIX") and new["PREFIX"] != t["PREFIX"]:
        # Whatever follows but a lower-case letter: a name (AERIE_TOKEN), a
        # glob (AERIE_*), a name a program builds (AERIE_{id}_INSTALLER,
        # "AERIE_" + id, AERIE_${k}) or one a comment stands in (AERIE_<ID>).
        out.append(("prefix", re.compile(rf"{AT}{re.escape(t['PREFIX'])}_(?![a-z])"), new["PREFIX"] + "_"))
    if new.get("COMMAND") and new["COMMAND"] != t["COMMAND"]:
        # The command as a word: typed, run, a file of that name, the word
        # its lines start with, or the first part of a name made from it
        # (the container's, a doc's). Never inside a longer word, and never
        # the folder a space's repository carries (.aerie), which is kept.
        out.append(("command", re.compile(rf"(?:(?<![\w.$])|(?<=\\[ntr0])){re.escape(t['COMMAND'])}(?!\w)"), new["COMMAND"]))
    return out


def rewrite(text, rs, keep):
    """The text with each rule applied outside what is kept, and the count of each kind."""
    counts = collections.Counter()
    spans = [(m.start(), m.end()) for m in keep.finditer(text)] if keep.pattern else []
    out, at = [], 0
    for a, b in spans + [(len(text), len(text))]:
        piece = text[at:a]
        for k, pat, rep in rs:
            piece, n = pat.subn(rep, piece)
            counts[k] += n
        out.append(piece)
        out.append(text[a:b])
        at = b
    return "".join(out), counts


def table_text(text, t, new):
    """The table with the new names on their lines and the ones they replace
    first on their earlier lists."""
    for key, val in new.items():
        if not val or val == t[key]:
            continue
        text = re.sub(rf'^PRODUCT_{key}=".*"$', f'PRODUCT_{key}="{val}"', text, count=1, flags=re.M)
        lst = EARLIER.get(key)
        if not lst:
            # A name nothing answers to under an earlier spelling (the short
            # name, the edition): an install keeps what it was made with.
            continue
        was = t.get(lst, "")
        text = re.sub(rf'^PRODUCT_{lst}=".*"$', f'PRODUCT_{lst}="{" ".join(x for x in (t[key], was) if x)}"', text, count=1, flags=re.M)
    if new.get("PREFIX") and new["PREFIX"] != t["PREFIX"]:
        # What is handed on under an earlier name is handed under the name
        # it has today as well: scripts written now read that one.
        handed = t.get("HANDED_VARIABLES", "").split()
        renamed = dict(x.split("=", 1) for x in t.get("RENAMED_VARIABLES", "").split() if "=" in x)
        olds = t.get("EARLIER_PREFIXES", "").split()
        todays = []
        for h in handed:
            p = next((p for p in olds if h.startswith(p + "_")), None)
            n = f"{t['PREFIX']}_{renamed.get(h, h[len(p) + 1:])}" if p else ""
            if n and n not in todays:
                todays.append(n)
        text = re.sub(r'^PRODUCT_HANDED_VARIABLES=".*"$', f'PRODUCT_HANDED_VARIABLES="{" ".join(todays + handed)}"', text, count=1, flags=re.M)
    if new.get("COMMAND") and not new.get("SAY"):
        # The word the command's lines start with is the command's own.
        text = table_text(text, t, {"SAY": new["COMMAND"]}) if t["SAY"] == t["COMMAND"] else text
    return text


def tracked(root):
    out = subprocess.run(["git", "-C", root, "ls-files", "-z"], capture_output=True, check=True).stdout
    return [f for f in out.decode().split("\0") if f]


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    ap.add_argument("--name")
    ap.add_argument("--short")
    ap.add_argument("--edition")
    ap.add_argument("--command")
    ap.add_argument("--slug")
    ap.add_argument("--prefix")
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("root", nargs="?", default=os.path.join(HERE, ".."))
    a = ap.parse_args()
    root = os.path.abspath(a.root)
    t = product.read(os.path.join(root, TABLE))
    new = {"NAME": a.name, "SHORT": a.short, "EDITION": a.edition, "COMMAND": a.command, "SLUG": a.slug, "PREFIX": a.prefix}
    if a.edition and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]*( [A-Za-z0-9]+){0,3}", a.edition):
        sys.exit("product-rename: --edition is words of letters and digits, one space between them")
    for key, val in new.items():
        if key != "EDITION" and val and not re.fullmatch(r"[A-Za-z][A-Za-z0-9]{1,30}", val):
            sys.exit(f"product-rename: --{key.lower()} is letters and digits, starting with a letter")
    if new["PREFIX"] and not new["PREFIX"].isupper():
        sys.exit("product-rename: --prefix is in capitals, as a variable's is")
    rs, keep = rules(t, new), kept(t)
    if not rs:
        sys.exit("product-rename: nothing to change: name at least one of --name, --short, --edition, --command, --slug, --prefix")
    by_kind, files, moves = collections.Counter(), collections.Counter(), []
    for f in tracked(root):
        path = os.path.join(root, f)
        if f.startswith(NEVER) or os.path.islink(path) or not os.path.isfile(path):
            continue
        to, _ = rewrite(f, rs, keep)
        if to != f:
            moves.append((f, to))
        try:
            with open(path, encoding="utf-8") as fh:
                text = fh.read()
        except (UnicodeDecodeError, OSError):
            continue
        out, counts = rewrite(text, rs, keep)
        if counts:
            by_kind.update(counts)
            files[kind(f)] += 1
            if a.apply:
                with open(path, "w", encoding="utf-8") as fh:
                    fh.write(out)
    for k, n in sorted(by_kind.items()):
        print(f"  {k:8} {n} use(s)")
    for k, n in sorted(files.items()):
        print(f"  {n} {k} file(s)")
    print(f"  {len(moves)} file(s) renamed")
    if not a.apply:
        print("dry: nothing written (--apply rewrites the tree)")
        return 0
    for f, to in moves:
        os.makedirs(os.path.dirname(os.path.join(root, to)) or root, exist_ok=True)
        subprocess.run(["git", "-C", root, "mv", "-k", f, to], check=True)
    # The folders a move emptied.
    for d in sorted({os.path.dirname(f) for f, _ in moves}, key=len, reverse=True):
        while d and os.path.isdir(os.path.join(root, d)) and not os.listdir(os.path.join(root, d)):
            os.rmdir(os.path.join(root, d))
            d = os.path.dirname(d)
    with open(os.path.join(root, TABLE), encoding="utf-8") as fh:
        text = fh.read()
    with open(os.path.join(root, TABLE), "w", encoding="utf-8") as fh:
        fh.write(table_text(text, t, {k: v for k, v in new.items() if v}))
    # The blocks the table is carried in, the ratchet, and the pages written
    # from the tree, whose words are cut at a width a new name moves.
    for tool in (["tools/names-carry.py", "--write"], ["scripts/lib/lint-checks.py", "oldname", "--write"], ["tools/api-doc.py"]):
        subprocess.run([sys.executable, os.path.join(root, tool[0]), *tool[1:]], cwd=root, check=True)
    print("applied: the table, the tree and the carried blocks")
    return 0


if __name__ == "__main__":
    sys.exit(main())
