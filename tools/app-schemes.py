#!/usr/bin/env python3
"""Write the companion app's color schemes from the design record, both
halves, so the app's twelve are the dashboard's by construction rather than
a copy kept by hand.

    aerie design json | python3 tools/app-schemes.py

rewrites Schemes.all in apps/android/.../ui/Theme.kt in place and says how many
it wrote. A theme without a light half is refused: the app offers Light for
every scheme, as the gear does.
"""
import json
import os
import sys

# A scheme that fills what is pressed apart from its second color (index.html's --lit).
LIT = {"Default": (", lit = 0xFFFF8F4A", ", lit = 0xFFB8470F"),
       # Nostromo fills what is pressed with its accent: one color means chosen there.
       "Nostromo": (", lit = 0xFFF2A516", ", lit = 0xFFA83612")}
KEYS = ["bg", "panel", "ink", "dim", "line", "accent", "warn", "bad", "note"]
THEME_KT = os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "apps", "android", "app", "src", "main",
                        "java", "org", "aerieos", "app", "ui", "Theme.kt")


def half(cols, name, which):
    got = {c["name"]: c["hex"] for c in cols or []}
    missing = [k for k in KEYS if k not in got]
    if missing:
        sys.exit(f"app-schemes: {name}'s {which} half has no {', '.join(missing)}")
    return ", ".join("0xFF" + got[k].lstrip("#").upper() for k in KEYS)


def main():
    record = json.load(sys.stdin)
    rows = []
    for t in record["language"]["themes"]:
        rows.append(f'        Scheme("{t["name"]}",\n'
                    f'            Half({half(t.get("colors"), t["name"], "dark")}{LIT.get(t["name"], ("", ""))[0]}),\n'
                    f'            Half({half(t.get("light"), t["name"], "light")}, light = true{LIT.get(t["name"], ("", ""))[1]})),')
    with open(THEME_KT) as f:
        src = f.read()
    start = src.index("    val all = listOf(\n") + len("    val all = listOf(\n")
    end = src.index("    )\n", start)
    with open(THEME_KT, "w") as f:
        f.write(src[:start] + "\n".join(rows) + "\n" + src[end:])
    print(f"app-schemes: wrote {len(rows)} schemes, both halves, into {os.path.relpath(THEME_KT)}")


if __name__ == "__main__":
    main()
