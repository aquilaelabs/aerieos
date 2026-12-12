#!/usr/bin/env python3
"""The product's words, written into the files that cannot read the table.

scripts/lib/names says each name once. The node agent runs from a zip on a
machine that holds none of the tree, and a provisioner is one script a
person pipes into a shell: each carries the words it needs in a block this
tool writes from the table, between two marked lines, so a rename is still
an edit to the table and then

    python3 tools/names-carry.py --write

`--check` (what aerie lint runs) fails when a block is not what the table
says. Standard library only.
"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "scripts" / "lib"))
import product  # noqa: E402

OPEN = "the product's words, written from scripts/lib/names by tools/names-carry.py: edit the table, never this block"
CLOSE = "the end of the product's words"


def python_block():
    """What the node agent's names.py carries."""
    t = product
    return "\n".join((
        f"SLUG = {t.SLUG!r}",
        f"ORIGIN = {t.ORIGIN!r}",
        f"EARLIER_SLUGS = {t.EARLIER_SLUGS!r}",
        f"PREFIX = {t.PREFIX!r}",
        f"EARLIER_PREFIXES = {t.EARLIER_PREFIXES!r}",
        f"RENAMED = {dict(sorted(t.RENAMED.items()))!r}",
        f"HANDED = {t.HANDED!r}",
    )).replace("'", '"')


def shell_block():
    """What a provisioner carries: the same, as a shell's words."""
    t = product
    return "\n".join((
        "# shellcheck disable=SC2034  # the table's words, whole, whether this script reads each or not",
        "{",
        f"PRODUCT_SLUG={t.SLUG}",
        f"PRODUCT_ORIGIN={t.ORIGIN}",
        f'PRODUCT_EARLIER_SLUGS="{" ".join(t.EARLIER_SLUGS)}"',
        f"PRODUCT_PREFIX={t.PREFIX}",
        f'PRODUCT_EARLIER_PREFIXES="{" ".join(t.EARLIER_PREFIXES)}"',
        f'PRODUCT_RENAMED_VARIABLES="{" ".join(f"{k}={v}" for k, v in sorted(t.RENAMED.items()))}"',
        f'PRODUCT_HANDED_VARIABLES="{" ".join(t.HANDED)}"',
        "}",
    )) + SHELL_READERS


# How a shell script reads those words for what a machine keeps, carried
# whole with them (scripts/lib/takeover.sh's product_found is the same rule
# for the controller's own files): a name is today's where the machine has
# it under today's slug or under none, the earlier one where only that is.
SHELL_READERS = r"""
# shellcheck disable=SC2329  # the readers, whole, whether this script calls each or not
{
# product_found DIR PATTERN: DIR/PATTERN with {slug} as the slug this machine
# has it under, today's where it has none. The answer is in REPLY.
product_found() {
    local s p first=""
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        p="$1/${2//\{slug\}/$s}"
        [ -n "$first" ] || first="$p"
        if [ -e "$p" ] || [ -L "$p" ]; then REPLY="$p"; return 0; fi
    done
    REPLY="$first"
}
# product_unit WORD: the name of the unit SLUG-WORD this machine has
# (systemd, OpenRC or runit), today's where it has none. In REPLY.
product_unit() {
    local s
    for s in $PRODUCT_SLUG $PRODUCT_EARLIER_SLUGS; do
        if [ -e "/etc/systemd/system/$s-$1.service" ] || [ -e "/etc/init.d/$s-$1" ] \
           || [ -e "/etc/local.d/$s-$1.start" ] || [ -d "/etc/sv/$s-$1" ]; then REPLY="$s-$1"; return 0; fi
    done
    REPLY="$PRODUCT_SLUG-$1"
}
# nft_named FILE WORD: an nftables file written with NFT_TABLE and a line
# NFT_GONE in it, given its table's name (today's slug and WORD), with each
# name the table had before taken out first, so a machine set up before is
# left with one table and not two.
nft_named() {
    local tmp
    tmp="$(mktemp)"
    awk -v slug="$PRODUCT_SLUG" -v earlier="$PRODUCT_EARLIER_SLUGS" -v w="$2" '
        $0 == "NFT_GONE" { n = split(earlier, e, " "); for (i = 1; i <= n; i++) printf "table inet %s_%s\ndelete table inet %s_%s\n", e[i], w, e[i], w; next }
        { gsub(/NFT_TABLE/, slug "_" w); print }' "$1" > "$tmp" && cat "$tmp" > "$1"
    rm -f "$tmp"
}
}"""


CARRIERS = {
    "scripts/agent/aerieos_agent/names.py": python_block,
    "nodes/bb-session": python_block,
    "nodes/provision-linux.sh": shell_block,
    "nodes/provision-macos.sh": shell_block,
}


def carried(text, block):
    """`text` with each of its marked blocks replaced by `block`, or None
    where the file has none, or an opening line without its closing line (a
    provisioner carries a second program inside it, with a block of its own)."""
    lines = text.split("\n")
    opens = [i for i, ln in enumerate(lines) if ln.strip() == f"# >>> {OPEN}"]
    closes = [i for i, ln in enumerate(lines) if ln.strip() == f"# <<< {CLOSE}"]
    if not opens or len(opens) != len(closes) \
       or any(c < o for o, c in zip(opens, closes, strict=True)) \
       or any(o < c for o, c in zip(opens[1:], closes[:-1], strict=True)):
        return None
    out, at = [], 0
    for o, c in zip(opens, closes, strict=True):
        out += lines[at:o + 1] + block.split("\n")
        at = c
    return "\n".join(out + lines[at:])


def main(argv):
    write = argv[:1] == ["--write"]
    if not write and argv[:1] != ["--check"]:
        sys.exit(__doc__.strip())
    bad = 0
    for rel, make in CARRIERS.items():
        path = ROOT / rel
        text = path.read_text(encoding="utf-8")
        want = carried(text, make())
        if want is None:
            print(f"  [FAIL] {rel}: no block between '# >>> {OPEN}' and '# <<< {CLOSE}'")
            bad += 1
        elif want != text:
            if write:
                path.write_text(want, encoding="utf-8")
                print(f"  [ok]   {rel}: its words written from the table")
            else:
                print(f"  [FAIL] {rel}: its words are not the table's: python3 tools/names-carry.py --write")
                bad += 1
    if not bad and not write:
        print(f"  [ok]   the {len(CARRIERS)} files that carry the product's words say what scripts/lib/names says")
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
