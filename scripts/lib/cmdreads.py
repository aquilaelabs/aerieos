"""Whether a shell line only reads: what a coding agent need not ask its person
about, whichever agent it is (bb-agent-hook answers for it where the agent
reads a hook's approval). The answer is yes only for a line this reads whole:
commands from the list below, joined by a pipe, && , || or ;, with nothing a
shell would expand or run inside it and nothing written but to /dev/null. What
it does not know is a no, which is the agent's own question and no refusal.

The person said yes to this for every agent (searching, listing and reading
files, and git's status, log and diff), so a command is added here only if no
option of it writes a file, runs a program or waits for ever, or if those
options are named beside it.
"""
import re

# Nothing these take writes or runs anything.
PLAIN = {"cat", "head", "wc", "ls", "pwd", "cd", "grep", "egrep", "fgrep", "stat", "cut", "tr", "nl", "du", "df", "basename", "dirname",
         "realpath", "readlink", "which", "echo", "true", "diff", "cmp", "comm"}
# ...and these but for the options beside them: one that begins so is a no.
BUT = {
    "tail": ("-f", "-F", "--f", "--retry"),
    "sort": ("-o", "--o", "--c", "-T", "--t"),
    "rg": ("--pre", "--hostname-bin", "-z", "--search-zip"),
    "find": ("-exec", "-ok", "-delete", "-fprint", "-fls"),
}
GIT = {"status", "log", "diff", "show", "ls-files", "blame", "rev-parse", "shortlog", "describe"}
GIT_BUT = ("-o", "--ou", "--ext-diff", "--textconv", "--exec", "--upload-pack", "--no-index", "--show-signature")
_JOINS = {"|", "||", "&&", ";"}
# The only redirections a reading line carries: its errors away or with its words.
_QUIET = re.compile(r"(?<![^\s])(?:2>\s?/dev/null|2>&1)(?![^\s;|&])")


def _words(line):
    """The line as [(word, whether any of it was quoted)] and its joins as
    (join, None), or None for one a shell would do more with than run."""
    out, cur, quoted, i, n = [], None, False, 0, len(line)

    def end():
        nonlocal cur, quoted
        if cur is not None:
            out.append((cur, quoted))
        cur, quoted = None, False
    while i < n:
        c = line[i]
        if c == "'":
            j = line.find("'", i + 1)
            if j < 0:
                return None
            cur, quoted, i = (cur or "") + line[i + 1:j], True, j + 1
        elif c == '"':
            cur, quoted, i = cur or "", True, i + 1
            while i < n and line[i] != '"':
                if line[i] in "$`":
                    return None
                if line[i] == "\\" and i + 1 < n:
                    cur += line[i] + line[i + 1]
                    i += 2
                    continue
                cur += line[i]
                i += 1
            if i >= n:
                return None
            i += 1
        elif c in " \t":
            end()
            i += 1
        elif c in "|&;":
            end()
            j = i + 1 if line[i:i + 2] not in ("||", "&&") else i + 2
            out.append((line[i:j], None))
            i = j
        elif c in "$`\\\n\r<>(){}#!" or ord(c) < 32:
            return None
        else:
            cur, i = (cur or "") + c, i + 1
    end()
    return out


def _reads(words):
    """Whether one command of the line, its words, only reads."""
    name, quoted = words[0]
    args = [w for w, _q in words[1:]]
    if quoted:
        return False
    if name in PLAIN:
        return True
    if name == "git":
        return bool(args) and args[0] in GIT and not any(a.startswith(GIT_BUT) for a in args[1:]) \
            and not any("*" in w or "?" in w or "[" in w for w, q in words[2:] if not q)
    but = BUT.get(name)
    if but is None:
        return False
    for w, q in words[1:]:
        # A name the shell fills in may begin with a dash and be an option.
        if w.startswith(but) or (not q and re.search(r"[*?\[]", w)):
            return False
        # -rn and the like: a letter of the list's among several.
        if re.fullmatch(r"-[A-Za-z]{2,}", w) and name in ("tail", "sort") and any(len(b) == 2 and b[1] in w[1:] for b in but):
            return False
    return True


def reads_only(line):
    """Whether the whole line is commands that only read."""
    line = str(line or "").strip()
    if not line or len(line) > 4000:
        return False
    got = _words(_QUIET.sub(" ", line))
    if not got:
        return False
    cmds, cur = [], []
    for w, q in got:
        if q is None:
            if w not in _JOINS or not cur:
                return False
            cmds.append(cur)
            cur = []
        else:
            cur.append((w, q))
    if not cur:
        return False
    return all(_reads(c) for c in [*cmds, cur])
