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
    ))


CARRIERS = {
    "scripts/agent/aerieos_agent/names.py": python_block,
    "nodes/bb-session": python_block,
    "nodes/provision-linux.sh": shell_block,
    "nodes/provision-macos.sh": shell_block,
}


def carried(text, block):
    """`text` with its marked block replaced by `block`, or None where the
    file has no such block (one opening line and one closing line)."""
    lines = text.split("\n")
    opens = [i for i, ln in enumerate(lines) if ln.strip() == f"# >>> {OPEN}"]
    closes = [i for i, ln in enumerate(lines) if ln.strip() == f"# <<< {CLOSE}"]
    if len(opens) != 1 or len(closes) != 1 or closes[0] < opens[0]:
        return None
    return "\n".join(lines[:opens[0] + 1] + block.split("\n") + lines[closes[0]:])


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
