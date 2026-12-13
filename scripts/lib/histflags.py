"""The flags every notebook history verb takes, read one way: `-n N` (or
--last N), `--all`, `--since 7d` or `--since YYYY-MM-DD`, `--find TEXT`.
Shared by aerie roadmap history, aerie bug history and aerie history, which
each carried their own copy: a count that was not a number was a traceback
in two of them and showed everything in the third."""
import sys
import time

from say import SAY

USAGE = "[-n N|--all] [--since 7d|YYYY-MM-DD] [--find TEXT]"


def read(words, verb, limit=20):
    """(limit, since, find) out of `words`, or the verb's usage said and an
    exit: an unknown word, a flag with no value, a count that is not a
    whole number above nought, or a date that is neither a day count nor
    YYYY-MM-DD. `since` is a Unix time; `limit` None is every line."""
    since, find, i = None, None, 0

    def bad(why):
        print(f"{SAY} ERROR: {why}\nusage: aerie {verb} {USAGE}", file=sys.stderr)
        sys.exit(1)

    while i < len(words):
        a = words[i]
        if a == "--all":
            limit, i = None, i + 1
            continue
        if a not in ("-n", "--last", "--since", "--find", "-f"):
            bad(f"aerie {verb} does not take {a}")
        if i + 1 >= len(words):
            bad(f"{a} needs its value after it")
        v = words[i + 1]
        if a in ("-n", "--last"):
            if not v.isdigit() or int(v) < 1:
                bad(f"{a} takes a count of lines, a whole number from 1: {v!r}")
            limit = int(v)
        elif a == "--since":
            if v.rstrip("d").isdigit():
                since = int(time.time()) - int(v.rstrip("d")) * 86400
            else:
                try:
                    since = int(time.mktime(time.strptime(v, "%Y-%m-%d")))
                except ValueError:
                    bad(f"not a date or a day count: {v}")
        else:
            find = v
        i += 2
    return limit, since, find
